import os
import tempfile
import unittest
from datetime import date

_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_db.close()
os.environ["OKGHUMO_DB_PATH"] = _db.name

from fastapi.testclient import TestClient
from app.main import app
from app.db import _connect, list_bookings


class BackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        login = cls.client.post("/api/auth/login", json={"username": "vendor", "password": "vendor123"})
        assert login.status_code == 200

    def test_draft_writes_nothing(self):
        before = len(list_bookings())
        response = self.client.post("/api/copilot/text", json={
            "message": "kal 10 baje 4 log 16km rafting add kar do"
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "draft")
        self.assertEqual(len(list_bookings()), before)

    def test_double_confirm_books_once(self):
        draft = {
            "activity_code": "RAFT_16KM", "date": date.today().isoformat(), "slot_time": "10:00",
            "pax_count": 2, "customer_name": "Test Guest", "agent_name": "Direct Walk-in",
            "payment_status": "pending_proof", "payment_method": "UPI",
        }
        payload = {"draft": draft, "idempotency_key": "test-double-confirm"}
        first = self.client.post("/api/bookings/confirm", json=payload)
        second = self.client.post("/api/bookings/confirm", json=payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()["booking"]["booking_id"], second.json()["booking"]["booking_id"])
        self.assertEqual(len([b for b in list_bookings() if b["booking_id"] == first.json()["booking"]["booking_id"]]), 1)

    def test_overbooking_blocked(self):
        draft = {
            "activity_code": "RAFT_16KM", "date": "2026-12-31", "slot_time": "10:00",
            "pax_count": 25, "customer_name": "Test Guest", "agent_name": "Direct Walk-in",
            "payment_status": "pending_proof", "payment_method": "UPI",
        }
        response = self.client.post("/api/bookings/confirm", json={
            "draft": draft, "idempotency_key": "test-overbooking"
        })
        self.assertEqual(response.status_code, 409)

    def test_cross_vendor_access_refused(self):
        conn = _connect()
        conn.execute("INSERT OR IGNORE INTO vendors (vendor_id,name,cities,status,created_at) VALUES ('V_OTHER','Other','[]','Active','2026-01-01')")
        conn.execute("""INSERT OR IGNORE INTO bookings (booking_id,vendor_id,activity_code,date,slot_time,pax_count,
            gross_amount_paise,created_at) VALUES ('OKG-OTHER','V_OTHER','RAFT_16KM','2026-12-31','10:00',1,10000,'2026-01-01')""")
        conn.commit()
        conn.close()
        response = self.client.get("/api/bookings/OKG-OTHER")
        self.assertEqual(response.status_code, 403)

    def test_overview_settlement_totals_match(self):
        overview = self.client.get("/api/overview").json()
        settlement = self.client.get("/api/settlements").json()
        self.assertEqual(overview["total_revenue_paise"], settlement["gross_sales_paise"])


if __name__ == "__main__":
    unittest.main()
