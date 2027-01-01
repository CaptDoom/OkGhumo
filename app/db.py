import bcrypt
import json
import os
import secrets
import sqlite3
import threading
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Kolkata")

DB_PATH = os.getenv("OKGHUMO_DB_PATH", "okghumo.db")
UPLOAD_DIR = os.getenv("OKGHUMO_UPLOAD_DIR", "var/uploads")
_lock = threading.RLock()


def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL,
    vendor_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS vendors (
    vendor_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    cities TEXT NOT NULL DEFAULT '[]',
    primary_color TEXT,
    secondary_color TEXT,
    gst_doc_uploaded INTEGER NOT NULL DEFAULT 0,
    pan_doc_uploaded INTEGER NOT NULL DEFAULT 0,
    gst_doc_path TEXT,
    pan_doc_path TEXT,
    vendor_doc_path TEXT,
    status TEXT NOT NULL DEFAULT 'Pending',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activities (
    activity_code TEXT PRIMARY KEY,
    vendor_id TEXT NOT NULL,
    title TEXT NOT NULL,
    mrp_paise INTEGER NOT NULL DEFAULT 0,
    discounted_paise INTEGER NOT NULL DEFAULT 0,
    b2b_paise INTEGER NOT NULL DEFAULT 0,
    gst_pct REAL NOT NULL DEFAULT 0,
    commission_pct REAL NOT NULL DEFAULT 0,
    advance_pct REAL NOT NULL DEFAULT 0,
    max_slot_pax INTEGER NOT NULL DEFAULT 0,
    min_age INTEGER NOT NULL DEFAULT 0,
    max_weight_kg INTEGER NOT NULL DEFAULT 0,
    pickup_location TEXT,
    spot_location TEXT,
    slots TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'Active',
    video_url TEXT
);
CREATE TABLE IF NOT EXISTS bookings (
    booking_id TEXT PRIMARY KEY,
    ticket_id TEXT,
    vendor_id TEXT NOT NULL,
    activity_code TEXT NOT NULL,
    date TEXT NOT NULL,
    slot_time TEXT NOT NULL,
    pax_count INTEGER NOT NULL,
    customer_name TEXT,
    customer_phone TEXT,
    agent_name TEXT,
    pricing_tier TEXT,
    base_amount_paise INTEGER NOT NULL DEFAULT 0,
    discount_paise INTEGER NOT NULL DEFAULT 0,
    gst_paise INTEGER NOT NULL DEFAULT 0,
    gross_amount_paise INTEGER NOT NULL DEFAULT 0,
    advance_pct REAL NOT NULL DEFAULT 0,
    advance_paid_paise INTEGER NOT NULL DEFAULT 0,
    balance_due_paise INTEGER NOT NULL DEFAULT 0,
    agent_commission_paise INTEGER NOT NULL DEFAULT 0,
    vendor_net_payout_paise INTEGER NOT NULL DEFAULT 0,
    payment_method TEXT,
    payment_status TEXT,
    video_sent INTEGER NOT NULL DEFAULT 0,
    needs_review INTEGER NOT NULL DEFAULT 0,
    idempotency_key TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    booking_id TEXT NOT NULL,
    vendor_id TEXT NOT NULL,
    customer_name TEXT,
    activity_code TEXT NOT NULL,
    date TEXT NOT NULL,
    slot_time TEXT NOT NULL,
    pax_count INTEGER NOT NULL,
    pickup_location TEXT,
    spot_location TEXT,
    status TEXT NOT NULL DEFAULT 'Active'
);
CREATE TABLE IF NOT EXISTS human_review (
    review_id TEXT PRIMARY KEY,
    vendor_id TEXT,
    booking_id TEXT,
    category TEXT,
    message TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS enquiries (
    enquiry_id TEXT PRIMARY KEY,
    vendor_id TEXT,
    customer_name TEXT,
    customer_phone TEXT,
    group_size INTEGER NOT NULL DEFAULT 0,
    activity_code TEXT,
    date TEXT,
    slot_time TEXT,
    status TEXT NOT NULL DEFAULT 'New',
    source TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customers (
    phone TEXT PRIMARY KEY,
    vendor_id TEXT,
    name TEXT,
    group_sizes TEXT NOT NULL DEFAULT '[]',
    bookings TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    booking_id TEXT,
    created_at TEXT NOT NULL
);
"""


def _now():
    return datetime.now(TZ).isoformat(timespec="seconds")


def _bool(v):
    return bool(v) if v is not None else False


def _activity_row_to_dict(row):
    d = dict(row)
    d["activity_code"] = d["activity_code"]
    d["name"] = d["title"]
    d["slots"] = json.loads(d["slots"] or "[]")
    d["mrp_inr"] = d["mrp_paise"] // 100
    d["discounted_inr"] = d["discounted_paise"] // 100
    d["b2b_inr"] = d["b2b_paise"] // 100
    d["prices_verified"] = False
    return d


def _vendor_row_to_dict(row, conn=None):
    d = dict(row)
    d["cities"] = json.loads(d["cities"] or "[]")
    d["gst_doc_uploaded"] = bool(d["gst_doc_uploaded"])
    d["pan_doc_uploaded"] = bool(d["pan_doc_uploaded"])
    if conn is not None:
        vid = d["vendor_id"]
        d["bookings_count"] = conn.execute(
            "SELECT COUNT(*) FROM bookings WHERE vendor_id=?", (vid,)
        ).fetchone()[0]
        rev = conn.execute(
            "SELECT COALESCE(SUM(gross_amount_paise),0) FROM bookings WHERE vendor_id=?", (vid,)
        ).fetchone()[0]
        d["revenue_paise"] = int(rev or 0)
        d["activities_count"] = conn.execute(
            "SELECT COUNT(*) FROM activities WHERE vendor_id=?", (vid,)
        ).fetchone()[0]
        d["open_reviews"] = conn.execute(
            "SELECT COUNT(*) FROM human_review WHERE vendor_id=? AND status='open'", (vid,)
        ).fetchone()[0]
    return d


def _booking_row_to_dict(row):
    d = dict(row)
    d["video_sent"] = bool(d["video_sent"])
    d["needs_review"] = bool(d["needs_review"])
    return d


def init_db():
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    with _lock:
        conn = _connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
            if conn.execute("SELECT COUNT(*) FROM vendors").fetchone()[0] == 0:
                _seed(conn)
                conn.commit()
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                _seed_users(conn)
                conn.commit()
            if conn.execute("SELECT COUNT(*) FROM settings").fetchone()[0] == 0:
                _seed_settings(conn)
                conn.commit()
        finally:
            conn.close()


def _hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def _seed_users(conn):
    now = _now()
    conn.execute(
        "INSERT INTO users (username,password_hash,role,vendor_id,created_at) VALUES (?,?,?,?,?)",
        ("admin", _hash_password("admin123"), "admin", None, now),
    )
    conn.execute(
        "INSERT INTO users (username,password_hash,role,vendor_id,created_at) VALUES (?,?,?,?,?)",
        ("vendor", _hash_password("vendor123"), "vendor", "V_RISH_01", now),
    )
    conn.execute(
        "INSERT INTO users (username,password_hash,role,vendor_id,created_at) VALUES (?,?,?,?,?)",
        ("vendor_bir", _hash_password("vendor123"), "vendor", "V_BIR_01", now),
    )
    conn.execute(
        "INSERT INTO users (username,password_hash,role,vendor_id,created_at) VALUES (?,?,?,?,?)",
        ("vendor_bungee", _hash_password("vendor123"), "vendor", "V_BUNG_01", now),
    )


def _seed(conn):
    now = _now()
    vendors = [
        ("V_RISH_01", "Demo Rafting Co.", ["Rishikesh"], "#D7192D", "#8E0E1C"),
        ("V_BIR_01", "Skyline Paragliding", ["Bir"], "#D7192D", "#8E0E1C"),
        ("V_BUNG_01", "Demo Bungee Co.", ["Rishikesh"], "#D7192D", "#8E0E1C"),
    ]
    for vid, name, cities, pc, sc in vendors:
        conn.execute(
            """INSERT INTO vendors (vendor_id,name,cities,primary_color,secondary_color,
               gst_doc_uploaded,pan_doc_uploaded,status,created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (vid, name, json.dumps(cities), pc, sc, 1, 1, "Active", now),
        )
    activities = [
        ("RAFT_12KM", "V_RISH_01", "12 km Rafting (Brahmpuri)", 80000, 60000, 50000, 0.05, 0.15, 0.30, 24, 14, 110, "Tapovan Office", "Brahmpuri Ghat", ["09:00", "11:00", "13:30", "15:30"], "https://example.com/videos/raft12.mp4"),
        ("RAFT_16KM", "V_RISH_01", "16 km Rafting (Shivpuri)", 120000, 100000, 85000, 0.05, 0.15, 0.30, 24, 16, 110, "Tapovan Office", "Shivpuri Beach", ["09:00", "10:00", "13:00", "15:00"], "https://example.com/videos/raft16.mp4"),
        ("BUNGEE_117M", "V_RISH_01", "117M Extreme Bungee", 400000, 350000, 300000, 0.18, 0.12, 0.50, 10, 12, 110, "Tapovan Hub", "Mohanchatti Jump Tower", ["09:30", "11:30", "14:00"], "https://example.com/videos/bungee.mp4"),
        ("GIANT_SWING", "V_RISH_01", "Giant Swing", 400000, 350000, 300000, 0.18, 0.12, 0.50, 8, 12, 110, "Tapovan Hub", "Mohanchatti Jump Tower", ["10:00", "12:00", "14:30"], "https://example.com/videos/swing.mp4"),
        ("PARA_GLIDE", "V_BIR_01", "Paragliding (Bir)", 350000, 300000, 260000, 0.18, 0.10, 0.40, 6, 12, 90, "Solang Base", "Solang Landing", ["09:00", "11:00", "13:00"], "https://example.com/videos/para.mp4"),
        ("SKI_BEGINNER", "V_BIR_01", "Skiing Beginner", 250000, 220000, 180000, 0.12, 0.10, 0.50, 8, 8, 100, "Manali Mall", "Solang Slopes", ["10:00", "12:00", "14:00"], "https://example.com/videos/ski.mp4"),
        ("BUNGEE_83M", "V_BUNG_01", "83M Bungee", 250000, 220000, 180000, 0.18, 0.12, 0.50, 4, 12, 100, "Bungee Office", "Bungee Tower", ["09:30", "12:30"], "https://example.com/videos/bungee83.mp4"),
        ("GIANT_SWING_2", "V_BUNG_01", "Giant Swing", 200000, 180000, 150000, 0.18, 0.12, 0.40, 2, 10, 90, "Bungee Office", "Bungee Tower", ["10:00", "11:30", "15:00"], "https://example.com/videos/swing2.mp4"),
    ]
    for a in activities:
        conn.execute(
            """INSERT INTO activities (activity_code,vendor_id,title,mrp_paise,discounted_paise,b2b_paise,
               gst_pct,commission_pct,advance_pct,max_slot_pax,min_age,max_weight_kg,
               pickup_location,spot_location,slots,status,video_url)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], a[8], a[9], a[10], a[11], a[12], a[13], json.dumps(a[14]), "Active", a[15]),
        )
    today = datetime.now(TZ).date().isoformat()
    conn.execute(
        """INSERT INTO bookings (booking_id,ticket_id,vendor_id,activity_code,date,slot_time,pax_count,
           customer_name,agent_name,pricing_tier,base_amount_paise,discount_paise,gst_paise,gross_amount_paise,
           advance_pct,advance_paid_paise,balance_due_paise,agent_commission_paise,vendor_net_payout_paise,
           payment_method,payment_status,video_sent,needs_review,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        ("OKG-1001", "TKT-1001", "V_RISH_01", "RAFT_16KM", today, "10:00", 6, "Rohan Verma", "Tapovan Travels", "B2B",
         510000, 0, 25500, 535500, 0.30, 535500, 0, 80325, 455175, "UPI", "paid_upi", 0, 0, now),
    )
    conn.execute(
        """INSERT INTO tickets (ticket_id,booking_id,vendor_id,customer_name,activity_code,date,slot_time,pax_count,pickup_location,spot_location,status)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        ("TKT-1001", "OKG-1001", "V_RISH_01", "Rohan Verma", "RAFT_16KM", today, "10:00", 6, "Tapovan Office", "Shivpuri Beach", "Active"),
    )


def _seed_settings(conn):
    now = _now()
    defaults = {
        "provider": "offline_stub",
        "model_id": "whisper-1",
        "api_key_set": "false",
        "demo_mode": os.getenv("DEMO_MODE", "false"),
    }
    for k, v in defaults.items():
        conn.execute("INSERT INTO settings (key,value,verified,updated_at) VALUES (?,?,?,?)", (k, v, 0, now))


# ---------- auth ----------

def hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password, password_hash):
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except Exception:
        return False


def create_session(user_id):
    sid = secrets.token_urlsafe(32)
    now = datetime.now()
    expires = now + timedelta(days=7)
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO sessions (id,user_id,created_at,expires_at) VALUES (?,?,?,?)",
                (sid, user_id, now.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds")),
            )
            conn.commit()
        finally:
            conn.close()
    return sid


def get_session(sid):
    if not sid:
        return None
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            if not row:
                return None
            if datetime.fromisoformat(row["expires_at"]) < datetime.now():
                conn.execute("DELETE FROM sessions WHERE id=?", (sid,))
                conn.commit()
                return None
            urow = conn.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone()
            if not urow:
                return None
            return {"session_id": sid, "user": dict(urow)}
        finally:
            conn.close()


def delete_session(sid):
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM sessions WHERE id=?", (sid,))
            conn.commit()
        finally:
            conn.close()


# ---------- vendors ----------

def list_vendors():
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute("SELECT * FROM vendors ORDER BY created_at").fetchall()
            return [_vendor_row_to_dict(r, conn) for r in rows]
        finally:
            conn.close()


def get_vendor(vendor_id):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM vendors WHERE vendor_id=?", (vendor_id,)).fetchone()
            if not row:
                return None
            return _vendor_row_to_dict(row, conn)
        finally:
            conn.close()


def create_vendor(name, cities=None, gst_doc_uploaded=False, pan_doc_uploaded=False,
                  primary_color="#008F7A", secondary_color="#00A884",
                  gst_doc_path=None, pan_doc_path=None, vendor_doc_path=None):
    cities = cities or []
    with _lock:
        conn = _connect()
        try:
            slug_source = cities[0] if cities else name
            slug = "".join(ch for ch in str(slug_source).upper() if ch.isalnum())[:4] or "VEND"
            row = conn.execute("SELECT COUNT(*) FROM vendors WHERE vendor_id LIKE ?", (f"V_{slug}_%",)).fetchone()[0]
            vid = f"V_{slug}_{row + 1:02d}"
            now = _now()
            conn.execute(
                """INSERT INTO vendors (vendor_id,name,cities,primary_color,secondary_color,
                   gst_doc_uploaded,pan_doc_uploaded,gst_doc_path,pan_doc_path,vendor_doc_path,status,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (vid, name, json.dumps(cities), primary_color, secondary_color,
                 int(bool(gst_doc_uploaded)), int(bool(pan_doc_uploaded)), gst_doc_path, pan_doc_path, vendor_doc_path, "Pending", now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM vendors WHERE vendor_id=?", (vid,)).fetchone()
            return _vendor_row_to_dict(row, conn)
        finally:
            conn.close()


def update_vendor_status(vendor_id, status):
    with _lock:
        conn = _connect()
        try:
            conn.execute("UPDATE vendors SET status=? WHERE vendor_id=?", (status, vendor_id))
            conn.commit()
            row = conn.execute("SELECT * FROM vendors WHERE vendor_id=?", (vendor_id,)).fetchone()
            if not row:
                return None
            return _vendor_row_to_dict(row, conn)
        finally:
            conn.close()


def delete_vendor(vendor_id):
    with _lock:
        conn = _connect()
        try:
            conn.execute("DELETE FROM activities WHERE vendor_id=?", (vendor_id,))
            conn.execute("DELETE FROM bookings WHERE vendor_id=?", (vendor_id,))
            conn.execute("DELETE FROM tickets WHERE vendor_id=?", (vendor_id,))
            conn.execute("DELETE FROM human_review WHERE vendor_id=?", (vendor_id,))
            conn.execute("DELETE FROM vendors WHERE vendor_id=?", (vendor_id,))
            conn.commit()
            return True
        finally:
            conn.close()


# ---------- activities ----------

def list_activities(vendor_id=None):
    with _lock:
        conn = _connect()
        try:
            if vendor_id and vendor_id != "all":
                rows = conn.execute("SELECT * FROM activities WHERE vendor_id=? ORDER BY activity_code", (vendor_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM activities ORDER BY activity_code").fetchall()
            return [_activity_row_to_dict(r) for r in rows]
        finally:
            conn.close()


def get_activity(activity_code):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM activities WHERE activity_code=?", (activity_code,)).fetchone()
            if not row:
                return None
            return _activity_row_to_dict(row)
        finally:
            conn.close()


def create_activity(vendor_id, data):
    with _lock:
        conn = _connect()
        try:
            slots = data.get("slots", [])
            if isinstance(slots, str):
                slots = [s.strip() for s in slots.split(",") if s.strip()]
            conn.execute(
                """INSERT INTO activities (activity_code,vendor_id,title,mrp_paise,discounted_paise,b2b_paise,
                   gst_pct,commission_pct,advance_pct,max_slot_pax,min_age,max_weight_kg,
                   pickup_location,spot_location,slots,status,video_url)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (data["activity_code"], vendor_id, data.get("title") or data.get("name"),
                 int(data.get("mrp_paise", 0)), int(data.get("discounted_paise", 0)), int(data.get("b2b_paise", 0)),
                 float(data.get("gst_pct", 0)), float(data.get("commission_pct", 0)), float(data.get("advance_pct", 0)),
                 int(data.get("max_slot_pax", 0)), int(data.get("min_age", 0)), int(data.get("max_weight_kg", 0)),
                 data.get("pickup_location", ""), data.get("spot_location", ""),
                 json.dumps(slots), data.get("status", "Active"), data.get("video_url")),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM activities WHERE activity_code=?", (data["activity_code"],)).fetchone()
            return _activity_row_to_dict(row)
        finally:
            conn.close()


# ---------- bookings ----------

def list_bookings(vendor_id=None):
    with _lock:
        conn = _connect()
        try:
            if vendor_id and vendor_id != "all":
                rows = conn.execute("SELECT * FROM bookings WHERE vendor_id=? ORDER BY created_at", (vendor_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM bookings ORDER BY created_at").fetchall()
            return [_booking_row_to_dict(r) for r in rows]
        finally:
            conn.close()


def get_booking(booking_id):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM bookings WHERE booking_id=?", (booking_id,)).fetchone()
            if not row:
                return None
            return _booking_row_to_dict(row)
        finally:
            conn.close()


def create_booking(record, idempotency_key=None):
    with _lock:
        conn = _connect()
        try:
            if idempotency_key:
                existing = conn.execute("SELECT booking_id FROM idempotency_keys WHERE key=?", (idempotency_key,)).fetchone()
                if existing:
                    bid = existing["booking_id"]
                    return get_booking(bid)
            conn.execute(
                """INSERT INTO bookings (booking_id,ticket_id,vendor_id,activity_code,date,slot_time,pax_count,
                   customer_name,customer_phone,agent_name,pricing_tier,base_amount_paise,discount_paise,gst_paise,
                   gross_amount_paise,advance_pct,advance_paid_paise,balance_due_paise,agent_commission_paise,
                   vendor_net_payout_paise,payment_method,payment_status,video_sent,needs_review,idempotency_key,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (record["booking_id"], record.get("ticket_id"), record["vendor_id"], record["activity_code"],
                 record["date"], record["slot_time"], record["pax_count"], record.get("customer_name"),
                 record.get("customer_phone"), record.get("agent_name"), record.get("pricing_tier"),
                 record.get("base_amount_paise", 0), record.get("discount_paise", 0), record.get("gst_paise", 0),
                 record.get("gross_amount_paise", 0), record.get("advance_pct", 0), record.get("advance_paid_paise", 0),
                 record.get("balance_due_paise", 0), record.get("agent_commission_paise", 0),
                 record.get("vendor_net_payout_paise", 0), record.get("payment_method"), record.get("payment_status"),
                 int(bool(record.get("video_sent", False))), int(bool(record.get("needs_review", False))), idempotency_key, _now()),
            )
            if idempotency_key:
                conn.execute(
                    "INSERT OR IGNORE INTO idempotency_keys (key,user_id,booking_id,created_at) VALUES (?,?,?,?)",
                    (idempotency_key, record.get("user_id", 0), record["booking_id"], _now()),
                )
            conn.commit()
            return get_booking(record["booking_id"])
        finally:
            conn.close()


def confirm_booking_transaction(record, idempotency_key, ticket, review=None):
    with _lock:
        conn = _connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT booking_id FROM idempotency_keys WHERE key=?", (idempotency_key,)
            ).fetchone()
            if existing:
                row = conn.execute("SELECT * FROM bookings WHERE booking_id=?", (existing["booking_id"],)).fetchone()
                if row and row["vendor_id"] == record["vendor_id"]:
                    return _booking_row_to_dict(row), True
                raise ValueError("idempotency_key_conflict")
            activity = conn.execute(
                "SELECT max_slot_pax FROM activities WHERE activity_code=? AND vendor_id=?",
                (record["activity_code"], record["vendor_id"]),
            ).fetchone()
            if not activity:
                raise ValueError("invalid_activity")
            booked = conn.execute(
                """SELECT COALESCE(SUM(pax_count),0) FROM bookings
                   WHERE activity_code=? AND date=? AND slot_time=? AND vendor_id=? AND
                   payment_status NOT IN ('rejected','cancelled')""",
                (record["activity_code"], record["date"], record["slot_time"], record["vendor_id"]),
            ).fetchone()[0]
            if record["pax_count"] > activity["max_slot_pax"] - int(booked):
                raise ValueError("overbooking")
            bmax = conn.execute("SELECT COALESCE(MAX(CAST(substr(booking_id,5) AS INTEGER)),1000) FROM bookings").fetchone()[0]
            tmax = conn.execute("SELECT COALESCE(MAX(CAST(substr(ticket_id,5) AS INTEGER)),1000) FROM tickets").fetchone()[0]
            record["booking_id"] = f"OKG-{int(bmax or 1000) + 1}"
            record["ticket_id"] = f"TKT-{int(tmax or 1000) + 1}"
            ticket["ticket_id"] = record["ticket_id"]
            ticket["booking_id"] = record["booking_id"]
            conn.execute(
                """INSERT INTO bookings (booking_id,ticket_id,vendor_id,activity_code,date,slot_time,pax_count,
                   customer_name,customer_phone,agent_name,pricing_tier,base_amount_paise,discount_paise,gst_paise,
                   gross_amount_paise,advance_pct,advance_paid_paise,balance_due_paise,agent_commission_paise,
                   vendor_net_payout_paise,payment_method,payment_status,video_sent,needs_review,idempotency_key,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (record["booking_id"], record["ticket_id"], record["vendor_id"], record["activity_code"],
                 record["date"], record["slot_time"], record["pax_count"], record.get("customer_name"),
                 record.get("customer_phone"), record.get("agent_name"), record.get("pricing_tier"),
                 record.get("base_amount_paise", 0), record.get("discount_paise", 0), record.get("gst_paise", 0),
                 record.get("gross_amount_paise", 0), record.get("advance_pct", 0), record.get("advance_paid_paise", 0),
                 record.get("balance_due_paise", 0), record.get("agent_commission_paise", 0),
                 record.get("vendor_net_payout_paise", 0), record.get("payment_method"), record.get("payment_status"),
                 0, int(bool(record.get("needs_review", False))), idempotency_key, _now()),
            )
            conn.execute(
                """INSERT INTO tickets (ticket_id,booking_id,vendor_id,customer_name,activity_code,date,slot_time,
                   pax_count,pickup_location,spot_location,status)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (ticket["ticket_id"], ticket["booking_id"], ticket["vendor_id"], ticket.get("customer_name"),
                 ticket["activity_code"], ticket["date"], ticket["slot_time"], ticket["pax_count"],
                 ticket.get("pickup_location"), ticket.get("spot_location"), ticket.get("status", "Active")),
            )
            conn.execute(
                "INSERT INTO idempotency_keys (key,user_id,booking_id,created_at) VALUES (?,?,?,?)",
                (idempotency_key, record.get("user_id", 0), record["booking_id"], _now()),
            )
            if review:
                conn.execute(
                    "INSERT INTO human_review (review_id,vendor_id,booking_id,category,message,status,created_at) VALUES (?,?,?,?,?,?,?)",
                    (f"REV-{int(conn.execute('SELECT COALESCE(MAX(CAST(substr(review_id,5) AS INTEGER)),1000) FROM human_review').fetchone()[0] or 1000) + 1}", record["vendor_id"], record["booking_id"],
                     review["category"], review["message"], "open", _now()),
                )
            conn.commit()
            row = conn.execute("SELECT * FROM bookings WHERE booking_id=?", (record["booking_id"],)).fetchone()
            return _booking_row_to_dict(row), False
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def update_booking(booking_id, **fields):
    if not fields:
        return get_booking(booking_id)
    with _lock:
        conn = _connect()
        try:
            cols = []
            vals = []
            for k, v in fields.items():
                if k in ("video_sent", "needs_review"):
                    v = int(bool(v))
                cols.append(f"{k}=?")
                vals.append(v)
            vals.append(booking_id)
            conn.execute(f"UPDATE bookings SET {','.join(cols)} WHERE booking_id=?", vals)
            conn.commit()
            return get_booking(booking_id)
        finally:
            conn.close()


# ---------- tickets ----------

def list_tickets(vendor_id=None):
    with _lock:
        conn = _connect()
        try:
            if vendor_id and vendor_id != "all":
                rows = conn.execute("SELECT * FROM tickets WHERE vendor_id=? ORDER BY ticket_id", (vendor_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM tickets ORDER BY ticket_id").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def create_ticket(record):
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """INSERT INTO tickets (ticket_id,booking_id,vendor_id,customer_name,activity_code,date,slot_time,
                   pax_count,pickup_location,spot_location,status)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (record["ticket_id"], record["booking_id"], record["vendor_id"], record.get("customer_name"),
                 record["activity_code"], record["date"], record["slot_time"], record["pax_count"],
                 record.get("pickup_location"), record.get("spot_location"), record.get("status", "Active")),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM tickets WHERE ticket_id=?", (record["ticket_id"],)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


# ---------- reviews / enquiries / customers ----------

def list_reviews(vendor_id=None, status=None):
    with _lock:
        conn = _connect()
        try:
            q = "SELECT * FROM human_review WHERE 1=1"
            params = []
            if vendor_id and vendor_id != "all":
                q += " AND vendor_id=?"
                params.append(vendor_id)
            if status:
                q += " AND status=?"
                params.append(status)
            q += " ORDER BY created_at"
            rows = conn.execute(q, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def create_review(vendor_id, booking_id, category, message, status="open"):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT COALESCE(MAX(CAST(substr(review_id,5) AS INTEGER)),1000) FROM human_review").fetchone()[0]
            rid = f"REV-{int(row or 1000) + 1}"
            now = _now()
            conn.execute(
                """INSERT INTO human_review (review_id,vendor_id,booking_id,category,message,status,created_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (rid, vendor_id, booking_id, category, message, status, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM human_review WHERE review_id=?", (rid,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def resolve_review(review_id):
    with _lock:
        conn = _connect()
        try:
            conn.execute("UPDATE human_review SET status='resolved' WHERE review_id=?", (review_id,))
            conn.commit()
            row = conn.execute("SELECT * FROM human_review WHERE review_id=?", (review_id,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()





def list_enquiries(vendor_id=None):
    with _lock:
        conn = _connect()
        try:
            if vendor_id and vendor_id != "all":
                rows = conn.execute("SELECT * FROM enquiries WHERE vendor_id=? ORDER BY created_at", (vendor_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM enquiries ORDER BY created_at").fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def create_enquiry(record):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT COALESCE(MAX(CAST(substr(enquiry_id,5) AS INTEGER)),1000) FROM enquiries").fetchone()[0]
            eid = record.get("enquiry_id") or f"ENQ-{int(row or 1000) + 1}"
            now = _now()
            conn.execute(
                """INSERT INTO enquiries (enquiry_id,vendor_id,customer_name,customer_phone,group_size,activity_code,
                   date,slot_time,status,source,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (eid, record.get("vendor_id"), record.get("customer_name"), record.get("customer_phone"),
                 record.get("group_size", 0), record.get("activity_code"), record.get("date"),
                 record.get("slot_time"), record.get("status", "New"), record.get("source", "AI Front Desk"), now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM enquiries WHERE enquiry_id=?", (eid,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


def get_customer(phone):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT * FROM customers WHERE phone=?", (phone,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["group_sizes"] = json.loads(d["group_sizes"] or "[]")
            d["bookings"] = json.loads(d["bookings"] or "[]")
            return d
        finally:
            conn.close()


def upsert_customer(phone, name, vendor_id=None, booking_id=None, group_size=None):
    with _lock:
        conn = _connect()
        try:
            existing = conn.execute("SELECT * FROM customers WHERE phone=?", (phone,)).fetchone()
            now = _now()
            if existing:
                d = dict(existing)
                bookings = json.loads(d["bookings"] or "[]")
                sizes = json.loads(d["group_sizes"] or "[]")
                if booking_id and booking_id not in bookings:
                    bookings.append(booking_id)
                if group_size is not None:
                    sizes.append(group_size)
                conn.execute(
                    "UPDATE customers SET name=?,vendor_id=?,group_sizes=?,bookings=? WHERE phone=?",
                    (name or d["name"], vendor_id or d["vendor_id"], json.dumps(sizes), json.dumps(bookings), phone),
                )
            else:
                bookings = [booking_id] if booking_id else []
                sizes = [group_size] if group_size is not None else []
                conn.execute(
                    """INSERT INTO customers (phone,vendor_id,name,group_sizes,bookings,created_at)
                       VALUES (?,?,?,?,?,?)""",
                    (phone, vendor_id, name, json.dumps(sizes), json.dumps(bookings), now),
                )
            conn.commit()
            return get_customer(phone)
        finally:
            conn.close()


# ---------- helpers ----------

def resolve_date(label=None):
    if not label:
        return date.today().isoformat()
    low = str(label).strip().lower()
    today = datetime.now(TZ).date()
    if low in ("today", "aaj"):
        return today.isoformat()
    if low in ("tomorrow", "kal"):
        return (today + timedelta(days=1)).isoformat()
    if low in ("parso", "parson"):
        return (today + timedelta(days=2)).isoformat()
    try:
        d = date.fromisoformat(low)
        return d.isoformat()
    except ValueError:
        return date.today().isoformat()


def booked_pax(activity_code, target_date, slot_time, vendor_id=None):
    with _lock:
        conn = _connect()
        try:
            if vendor_id and vendor_id != "all":
                row = conn.execute(
                    "SELECT COALESCE(SUM(pax_count),0) FROM bookings WHERE activity_code=? AND date=? AND slot_time=? AND vendor_id=? AND payment_status NOT IN ('rejected','cancelled')",
                    (activity_code, target_date, slot_time, vendor_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT COALESCE(SUM(pax_count),0) FROM bookings WHERE activity_code=? AND date=? AND slot_time=? AND payment_status NOT IN ('rejected','cancelled')",
                    (activity_code, target_date, slot_time),
                ).fetchone()
            return int(row[0] or 0)
        finally:
            conn.close()


def get_settlement_summary(vendor_id, target_date, period="daily", agent_name=None):
    td = resolve_date(target_date)
    target = date.fromisoformat(td)
    if period == "weekly":
        start = target - timedelta(days=6)
    elif period == "monthly":
        start = target - timedelta(days=29)
    else:
        start = target
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE vendor_id=? AND date BETWEEN ? AND ? AND payment_status NOT IN ('rejected','cancelled')",
                (vendor_id, start.isoformat(), target.isoformat()),
            ).fetchall()
            bs = [dict(r) for r in rows]
            if agent_name:
                bs = [b for b in bs if b.get("agent_name") == agent_name]
            gross = sum(b.get("gross_amount_paise", 0) for b in bs)
            gst = sum(b.get("gst_paise", 0) for b in bs)
            discount = sum(b.get("discount_paise", 0) for b in bs)
            agent_comm = sum(b.get("agent_commission_paise", 0) for b in bs)
            net = sum(b.get("vendor_net_payout_paise", 0) for b in bs)
            pending = sum(b.get("balance_due_paise", 0) for b in bs)
            return {
                "bookings_count": len(bs),
                "gross_sales_paise": gross,
                "gst_paise": gst,
                "discount_paise": discount,
                "agent_commission_paise": agent_comm,
                "net_vendor_payout_paise": net,
                "pending_balance_paise": pending,
            }
        finally:
            conn.close()


def next_booking_id():
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT COALESCE(MAX(CAST(substr(booking_id,5) AS INTEGER)),1000) FROM bookings").fetchone()[0]
            return f"OKG-{int(row or 1000) + 1}"
        finally:
            conn.close()

def next_ticket_id():
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT COALESCE(MAX(CAST(substr(ticket_id,5) AS INTEGER)),1000) FROM tickets").fetchone()[0]
            return f"TKT-{int(row or 1000) + 1}"
        finally:
            conn.close()


def get_setting(key, default=None):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT value,verified FROM settings WHERE key=?", (key,)).fetchone()
            if not row:
                return default, False
            return row["value"], bool(row["verified"])
        finally:
            conn.close()


def set_setting(key, value, verified=False):
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                "INSERT INTO settings (key,value,verified,updated_at) VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,verified=excluded.verified,updated_at=excluded.updated_at",
                (key, value, int(bool(verified)), _now()),
            )
            conn.commit()
        finally:
            conn.close()


init_db()

def get_idempotency_booking(key):
    with _lock:
        conn = _connect()
        try:
            row = conn.execute("SELECT booking_id FROM idempotency_keys WHERE key=?", (key,)).fetchone()
            if not row:
                return None
            return get_booking(row["booking_id"])
        finally:
            conn.close()


def resolve_reviews_for_booking(booking_id):
    with _lock:
        conn = _connect()
        try:
            conn.execute("UPDATE human_review SET status='resolved' WHERE booking_id=?", (booking_id,))
            conn.commit()
            rows = conn.execute("SELECT * FROM human_review WHERE booking_id=?", (booking_id,)).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
