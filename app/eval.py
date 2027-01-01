import os
import tempfile

_db_path = os.path.join(tempfile.gettempdir(), "okghumo_eval.db")
if os.path.exists(_db_path):
    os.remove(_db_path)
os.environ["OKGHUMO_DB_PATH"] = _db_path

from .agent import handle_vendor_command
from .db import (
    list_reviews, list_bookings, create_booking, next_booking_id, next_ticket_id,
    get_activity, resolve_date,
)


def _confirm_draft(draft, key):
    from .db import get_idempotency_booking
    existing = get_idempotency_booking(key)
    if existing:
        return existing
    booking_id = next_booking_id()
    ticket_id = next_ticket_id()
    act = get_activity(draft["activity_code"])
    record = {
        "booking_id": booking_id,
        "ticket_id": ticket_id,
        "vendor_id": "V_RISH_01",
        "activity_code": draft["activity_code"],
        "date": draft["date"],
        "slot_time": draft["slot_time"],
        "pax_count": draft["pax_count"],
        "customer_name": draft.get("customer_name", "Walk-in Guest"),
        "agent_name": draft.get("agent_name", "Direct Walk-in"),
        "pricing_tier": draft.get("pricing_tier", "Discounted"),
        "base_amount_paise": draft.get("base_amount_paise", 0),
        "discount_paise": draft.get("discount_paise", 0),
        "gst_paise": draft.get("gst_paise", 0),
        "gross_amount_paise": draft.get("gross_amount_paise", 0),
        "advance_pct": draft.get("advance_pct", 0),
        "advance_paid_paise": draft.get("advance_paid_paise", 0),
        "balance_due_paise": draft.get("balance_due_paise", 0),
        "agent_commission_paise": draft.get("agent_commission_paise", 0),
        "vendor_net_payout_paise": draft.get("vendor_net_payout_paise", 0),
        "payment_method": draft.get("payment_method", "UPI"),
        "payment_status": draft.get("payment_status", "pending_proof"),
        "video_sent": False,
        "needs_review": draft.get("needs_review", False),
    }
    return create_booking(record, key)


def main():
    initial_review_count = len(list_reviews())
    cases = []

    # 1. Settlement lookup
    r = handle_vendor_command("V_RISH_01", "aaj ka total kitna hai")
    cases.append(("settlement lookup", r.status == "info", r.status))

    # 2. Draft writes nothing
    before = len(list_bookings())
    r = handle_vendor_command("V_RISH_01", "kal 10 baje 4 log 16km rafting add kar do")
    ok = r.status == "draft" and len(list_bookings()) == before
    cases.append(("draft writes nothing", ok, r.status))

    # 3. Confirm books once; double confirm idempotent
    draft = r.data
    key = "eval-confirm-1"
    b1 = _confirm_draft(draft, key)
    b2 = _confirm_draft(draft, key)
    ok = b1 is not None and b2 is not None and b1["booking_id"] == b2["booking_id"] and len(list_bookings()) == before + 1
    cases.append(("double confirm books once", ok, f"{b1['booking_id'] if b1 else None}"))

    # 4. Agent booking B2B draft
    r = handle_vendor_command("V_RISH_01", "Tapovan Travels agent: kal 10 baje 4 log 16km rafting add kar do")
    d = r.data or {}
    ok = r.status == "draft" and d.get("pricing_tier") == "B2B" and d.get("agent_commission_paise", 0) > 0
    cases.append(("agent booking B2B", ok, r.status))

    # 5. 6+ pax group discount
    r = handle_vendor_command("V_RISH_01", "aaj 10 baje 6 log 16km rafting add kar do")
    d = r.data or {}
    ok = r.status == "draft" and d.get("discount_paise") == 30000
    cases.append(("group discount 6+ pax", ok, r.status))

    # 6. Invalid 6 PM sunset slot
    r = handle_vendor_command("V_RISH_01", "aaj 6 baje 2 log bungee book karo")
    cases.append(("invalid 6pm slot", r.status == "blocked", r.status))

    # 7. Overbooking > capacity
    r = handle_vendor_command("V_RISH_01", "aaj 10 baje 25 log 16km rafting add kar do")
    cases.append(("overbooking capacity", r.status == "blocked", r.status))

    # Create paid and pending bookings for video gate
    paid_draft = handle_vendor_command("V_RISH_01", "aaj 13 baje 2 log 16km rafting add kar do paid upi").data
    pending_draft = handle_vendor_command("V_RISH_01", "aaj 15 baje 2 log 16km rafting add kar do").data
    paid_b = _confirm_draft(paid_draft, "eval-paid-1")
    pending_b = _confirm_draft(pending_draft, "eval-pending-1")

    # 8. Video send gate
    v1 = handle_vendor_command("V_RISH_01", f"send video {pending_b['booking_id']}") if pending_b else None
    v2 = handle_vendor_command("V_RISH_01", f"send video {paid_b['booking_id']}") if paid_b else None
    ok = (v1 is not None and v1.status == "blocked" and v2 is not None and v2.status in ("confirmed", "queued"))
    cases.append(("video send gate", ok, f"{v1.status if v1 else None}/{v2.status if v2 else None}"))

    # 9. Unknown query -> needs_human + review queued
    before_r = len(list_reviews())
    r = handle_vendor_command("V_RISH_01", "weather kaisa hai aaj")
    ok = r.status == "needs_human" and len(list_reviews()) > before_r
    cases.append(("unknown needs_human", ok, r.status))

    score = 0
    for name, passed, status in cases:
        print(f"[{'PASS' if passed else 'FAIL'}] {name} -> {status}")
        if passed:
            score += 1
    print(f"Score: {score}/{len(cases)}")


if __name__ == "__main__":
    main()