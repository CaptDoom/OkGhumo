import os
try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass
import asyncio
import json
import secrets
from typing import Optional, List

from fastapi import FastAPI, Form, File, UploadFile, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .auth import current_user, require_role, user_vendor_id
from .db import (
    get_session, create_session, delete_session, hash_password, verify_password,
    list_vendors, get_vendor, create_vendor, update_vendor_status, delete_vendor,
    list_activities, get_activity, create_activity,
    list_bookings, get_booking, create_booking, update_booking,
    list_tickets, create_ticket,
    list_reviews, create_review, resolve_review, resolve_reviews_for_booking,
    list_enquiries, create_enquiry,
    get_customer, upsert_customer,
    resolve_date, booked_pax, get_settlement_summary,
    next_booking_id, next_ticket_id,
    get_idempotency_booking, confirm_booking_transaction,
    get_setting, set_setting,
    UPLOAD_DIR,
)
from .agent import transcribe_audio_bytes, handle_vendor_command, handle_admin_command
from .models import CopilotResponse, UserRole, ExtractedCommand, VendorIntent
from .guardrails import validate_booking_command
from .events import event_stream, broadcast
from .rag import init_rag_tables, ingest_document, retrieve, list_documents, delete_document
from . import agents as agents_mod
from . import llm as llm_mod

app = FastAPI(title="OkGhumo Operator Co-Pilot")


@app.get("/health")
def health():
    from .db import list_bookings, list_reviews
    return {"status": "ok", "bookings_count": len(list_bookings()), "open_reviews": len([r for r in list_reviews() if r["status"] == "open"])}

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_STATIC_DIR = os.path.join(_BASE_DIR, "static")
os.makedirs(_STATIC_DIR, exist_ok=True)
app.mount("/static", StaticFiles(directory=_STATIC_DIR), name="static")


@app.get("/")
def root():
    return FileResponse(os.path.join(_STATIC_DIR, "index.html"))


@app.on_event("startup")
async def _startup():
    import app.events as ev
    ev.set_loop(asyncio.get_event_loop())
    try:
        init_rag_tables()
    except Exception as e:
        print("rag init error", e)


# ---------- auth ----------

class LoginRequest(BaseModel):
    username: str
    password: str


_LOGIN_ATTEMPTS = {}

def _rate_limit_login(key):
    import time
    now = time.time()
    window = 300
    max_attempts = 5
    attempts = [t for t in _LOGIN_ATTEMPTS.get(key, []) if now - t < window]
    if len(attempts) >= max_attempts:
        return False
    return True

def _record_login_attempt(key, success):
    import time
    if success:
        _LOGIN_ATTEMPTS.pop(key, None)
        return
    _LOGIN_ATTEMPTS.setdefault(key, []).append(time.time())

@app.post("/api/auth/login")
def login(req: LoginRequest, request: Request, response: Response):
    from .db import _connect
    key = (request.client.host if request.client else "") + ":" + req.username
    if not _rate_limit_login(key):
        raise HTTPException(status_code=429, detail="Too many attempts. Try later.")
    conn = _connect()
    try:
        row = conn.execute("SELECT * FROM users WHERE username=?", (req.username,)).fetchone()
    finally:
        conn.close()
    if not row or not verify_password(req.password, row["password_hash"]):
        _record_login_attempt(key, False)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    _record_login_attempt(key, True)
    sid = create_session(row["id"])
    response.set_cookie("session_id", sid, httponly=True, samesite="lax", max_age=7 * 24 * 3600)
    return {"user": {"id": row["id"], "username": row["username"], "role": row["role"], "vendor_id": row["vendor_id"]}}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    sid = request.cookies.get("session_id")
    if sid:
        delete_session(sid)
    response.delete_cookie("session_id")
    return {"status": "logged_out"}


@app.get("/api/auth/me")
def me(request: Request):
    user = current_user(request)
    return {"user": user}


# ---------- helpers ----------

def _scope_vendor_id(request: Request, requested: Optional[str] = None):
    user = current_user(request)
    if user["role"] == "admin":
        return requested if requested and requested != "all" else None
    return user.get("vendor_id")


def _broadcast_sync(event):
    loop = asyncio.get_event_loop()
    try:
        loop.create_task(broadcast(event))
    except Exception:
        pass


# ---------- vendors ----------

@app.get("/api/vendors")
def api_list_vendors(request: Request):
    user = current_user(request)
    vendors = list_vendors()
    if user["role"] != "admin":
        vendors = [v for v in vendors if v["vendor_id"] == user.get("vendor_id")]
    return {"vendors": vendors}


@app.post("/api/vendors/onboard")
async def api_vendor_onboard(
    request: Request,
    name: str = Form(...),
    cities: str = Form(""),
    gst_doc_uploaded: bool = Form(False),
    pan_doc_uploaded: bool = Form(False),
    primary_color: str = Form("#008F7A"),
    secondary_color: str = Form("#00A884"),
    gst_file: Optional[UploadFile] = File(None),
    pan_file: Optional[UploadFile] = File(None),
    vendor_file: Optional[UploadFile] = File(None),
):
    require_role(request, "admin")
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    async def save_upload(upload, prefix):
        if not upload:
            return None
        allowed = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
        if upload.content_type not in allowed:
            raise HTTPException(status_code=400, detail="Invalid file type")
        ext = os.path.splitext(upload.filename or "")[1].lower()
        if ext not in {".pdf", ".jpg", ".jpeg", ".png", ".webp"}:
            ext = ".bin"
        content = await upload.read()
        if len(content) > 5 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="File too large")
        fname = f"{prefix}_{secrets.token_hex(8)}{ext}"
        path = os.path.join(UPLOAD_DIR, fname)
        with open(path, "wb") as f:
            f.write(content)
        return path
    gst_path = await save_upload(gst_file, "gst")
    pan_path = await save_upload(pan_file, "pan")
    vendor_path = await save_upload(vendor_file, "vendor")
    city_list = [c.strip() for c in cities.split(",") if c.strip()]
    profile = create_vendor(name, city_list, gst_doc_uploaded or bool(gst_path),
                            pan_doc_uploaded or bool(pan_path), primary_color, secondary_color,
                            gst_path, pan_path, vendor_path)
    await broadcast({"type": "vendor_updated", "vendor_id": profile["vendor_id"], "payload": profile})
    return {"status": "pending", "vendor": profile}


@app.patch("/api/vendors/{vendor_id}/status")
async def api_patch_vendor_status(request: Request, vendor_id: str, status: str = Form(...)):
    require_role(request, "admin")
    profile = update_vendor_status(vendor_id, status)
    if not profile:
        raise HTTPException(status_code=404, detail="Vendor not found")
    await broadcast({"type": "vendor_updated", "vendor_id": vendor_id, "payload": profile})
    return {"status": "updated", "vendor": profile}


@app.delete("/api/vendors/{vendor_id}")
async def api_delete_vendor(request: Request, vendor_id: str):
    require_role(request, "admin")
    delete_vendor(vendor_id)
    await broadcast({"type": "vendor_updated", "vendor_id": vendor_id, "payload": {"deleted": True}})
    return {"status": "deleted"}


@app.post("/api/vendors/{vendor_id}/activities")
async def api_add_activity(request: Request, vendor_id: str):
    user = current_user(request)
    if user["role"] != "admin" and user.get("vendor_id") != vendor_id:
        raise HTTPException(status_code=403, detail="Forbidden")
    body = await request.json()
    if not get_vendor(vendor_id):
        raise HTTPException(status_code=404, detail="Vendor not found")
    act = create_activity(vendor_id, body)
    await broadcast({"type": "vendor_updated", "vendor_id": vendor_id, "payload": {"activity": act}})
    return {"status": "created", "activity": act}


@app.get("/api/activities")
def api_list_activities(request: Request, vendor_id: Optional[str] = None):
    user = current_user(request)
    if user["role"] != "admin":
        vendor_id = user.get("vendor_id")
    vid = None if vendor_id in (None, "", "all") else vendor_id
    return {"activities": list_activities(vid)}


# ---------- copilot ----------

class TextRequest(BaseModel):
    message: str
    vendor_id: Optional[str] = None


@app.post("/api/copilot/text", response_model=CopilotResponse)
async def api_copilot_text(request: Request, req: TextRequest):
    user = current_user(request)
    vendor_id = user.get("vendor_id")
    if user["role"] == "admin" and req.vendor_id:
        vendor_id = req.vendor_id
    if user["role"] == "admin" and not vendor_id:
        vendor_id = "admin"
    if user["role"] == "admin" and vendor_id in (None, "", "admin"):
        resp = handle_admin_command(req.message)
    else:
        resp = handle_vendor_command(vendor_id, req.message)
    await broadcast({"type": "copilot", "vendor_id": vendor_id, "payload": resp.model_dump()})
    return resp


@app.post("/api/copilot/voice-note", response_model=CopilotResponse)
async def api_copilot_voice(request: Request, audio: UploadFile = File(...), vendor_id: Optional[str] = Form(None)):
    user = current_user(request)
    vid = user.get("vendor_id")
    if user["role"] == "admin" and vendor_id:
        vid = vendor_id
    if user["role"] == "admin" and not vid:
        vid = "admin"
    content = await audio.read()
    transcript = transcribe_audio_bytes(audio.filename or "note.webm", content)
    demo_mode = os.getenv("DEMO_MODE", "false").lower() == "true"
    if not transcript and not demo_mode:
        raise HTTPException(status_code=400, detail="Transcription failed")
    if user["role"] == "admin" and vid in (None, "", "admin"):
        resp = handle_admin_command(transcript)
    else:
        resp = handle_vendor_command(vid, transcript)
    if demo_mode and transcript == "Bhai kal 10 baje 4 log 16km rafting ke add kar do, payment screenshot bhej raha hoon":
        resp.demo_transcript = True
    data = resp.model_dump()
    await broadcast({"type": "copilot", "vendor_id": vid, "payload": data})
    return resp


# ---------- bookings ----------

class ConfirmBookingRequest(BaseModel):
    draft: dict
    idempotency_key: str


@app.post("/api/bookings/confirm")
async def api_confirm_booking(request: Request, req: ConfirmBookingRequest):
    user = current_user(request)
    vendor_id = user.get("vendor_id")
    if user["role"] == "admin" and req.draft.get("vendor_id"):
        vendor_id = req.draft.get("vendor_id")
    if user["role"] == "admin" and not vendor_id:
        vendor_id = "V_RISH_01"
    if not vendor_id:
        raise HTTPException(status_code=400, detail="vendor_id required")
    existing = get_idempotency_booking(req.idempotency_key)
    if existing:
        if existing["vendor_id"] != vendor_id:
            raise HTTPException(status_code=409, detail="Idempotency key belongs to another vendor")
        return {"status": "confirmed", "booking": existing, "idempotent": True}
    d = req.draft
    cmd = ExtractedCommand(
        intent=VendorIntent.CREATE_BOOKING,
        activity_code=d.get("activity_code"),
        pax_count=d.get("pax_count"),
        date_label=d.get("date"),
        slot_time=d.get("slot_time"),
        customer_name=d.get("customer_name", "Walk-in Guest"),
        agent_name=d.get("agent_name", "Direct Walk-in"),
        payment_status=d.get("payment_status", "pending_proof"),
        payment_method=d.get("payment_method", "UPI"),
    )
    ok, msg, computed = validate_booking_command(cmd, vendor_id)
    if not ok:
        status = 409 if "capacity" in msg.lower() else 400
        raise HTTPException(status_code=status, detail=msg)
    act = get_activity(cmd.activity_code)
    record = {
        "vendor_id": vendor_id,
        "activity_code": cmd.activity_code,
        "date": computed["date"],
        "slot_time": cmd.slot_time,
        "pax_count": cmd.pax_count,
        "customer_name": d.get("customer_name", "Walk-in Guest"),
        "customer_phone": d.get("customer_phone"),
        "agent_name": computed["agent_name"],
        "pricing_tier": computed["pricing_tier"],
        "base_amount_paise": computed["base_amount_paise"],
        "discount_paise": computed["discount_paise"],
        "gst_paise": computed["gst_paise"],
        "gross_amount_paise": computed["gross_amount_paise"],
        "advance_pct": computed["advance_pct"],
        "advance_paid_paise": computed["advance_paid_paise"],
        "balance_due_paise": computed["balance_due_paise"],
        "agent_commission_paise": computed["agent_commission_paise"],
        "vendor_net_payout_paise": computed["vendor_net_payout_paise"],
        "payment_method": cmd.payment_method,
        "payment_status": cmd.payment_status,
        "video_sent": False,
        "needs_review": computed["needs_review"],
        "user_id": user["id"],
    }
    ticket = {
        "vendor_id": vendor_id,
        "customer_name": d.get("customer_name", "Walk-in Guest"),
        "activity_code": cmd.activity_code,
        "date": computed["date"],
        "slot_time": cmd.slot_time,
        "pax_count": cmd.pax_count,
        "pickup_location": act["pickup_location"],
        "spot_location": act["spot_location"],
        "status": "Active",
    }
    review = {"category": "payment_proof", "message": "Payment proof pending"} if computed["needs_review"] else None
    try:
        booking, idempotent = confirm_booking_transaction(record, req.idempotency_key, ticket, review)
    except ValueError as exc:
        if str(exc) == "overbooking":
            raise HTTPException(status_code=409, detail="Overbooking")
        raise HTTPException(status_code=400, detail=str(exc))
    if idempotent:
        return {"status": "confirmed", "booking": booking, "idempotent": True}
    if d.get("customer_phone"):
        upsert_customer(d["customer_phone"], d.get("customer_name", "Walk-in Guest"),
                        vendor_id, booking["booking_id"], d["pax_count"])
    await broadcast({"type": "booking_created", "vendor_id": vendor_id, "payload": booking})
    return {"status": "confirmed", "booking": booking}


@app.get("/api/bookings")
def api_list_bookings(request: Request, vendor_id: Optional[str] = None):
    user = current_user(request)
    if user["role"] != "admin":
        vendor_id = user.get("vendor_id")
    vid = None if vendor_id in (None, "", "all") else vendor_id
    return {"bookings": list_bookings(vid), "tickets": list_tickets(vid)}


@app.get("/api/bookings/{booking_id}")
def api_get_booking(request: Request, booking_id: str):
    user = current_user(request)
    b = get_booking(booking_id)
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found")
    if user["role"] != "admin" and b["vendor_id"] != user.get("vendor_id"):
        raise HTTPException(status_code=403, detail="Forbidden")
    return {"booking": b}


@app.post("/api/bookings/{booking_id}/send-video")
async def api_send_video(request: Request, booking_id: str):
    user = current_user(request)
    from .guardrails import validate_video_send
    b = get_booking(booking_id)
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found")
    if user["role"] != "admin" and b["vendor_id"] != user.get("vendor_id"):
        raise HTTPException(status_code=403, detail="Forbidden")
    ok, msg = validate_video_send(b)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    creds = bool(os.getenv("VIDEO_API_KEY") or os.getenv("TWILIO_ACCOUNT_SID") or os.getenv("SENDGRID_API_KEY"))
    if not creds:
        return {"status": "queued (not sent)", "booking": b}
    update_booking(booking_id, video_sent=True)
    b = get_booking(booking_id)
    await broadcast({"type": "video_sent", "vendor_id": b["vendor_id"], "payload": b})
    return {"status": "sent", "booking": b}


@app.post("/api/bookings/{booking_id}/verify-payment")
async def api_verify_payment(request: Request, booking_id: str, action: str = Form(...)):
    require_role(request, "admin")
    b = get_booking(booking_id)
    if not b:
        raise HTTPException(status_code=404, detail="Booking not found")
    if action == "approve":
        update_booking(booking_id, payment_status="paid_upi", needs_review=False,
                       advance_paid_paise=b["gross_amount_paise"], balance_due_paise=0)
        resolve_reviews_for_booking(booking_id)
    else:
        update_booking(booking_id, payment_status="rejected", needs_review=True)
        create_review(b["vendor_id"], booking_id, "payment_proof", f"Payment rejected for {booking_id}")
    updated = get_booking(booking_id)
    await broadcast({"type": "review_resolved", "vendor_id": b["vendor_id"], "payload": updated})
    return {"status": action + "d", "booking": updated}


@app.post("/api/slots/cancel")
async def api_cancel_slot(request: Request, activity_code: str = Form(...), target_date: str = Form(...), slot_time: str = Form(...)):
    require_role(request, "admin")
    d = resolve_date(target_date)
    affected = [b["booking_id"] for b in list_bookings() if b["activity_code"] == activity_code and b["date"] == d and b["slot_time"] == slot_time]
    for bid in affected:
        update_booking(bid, needs_review=True)
    review = create_review("admin", None, "weather_reschedule", f"Slot cancelled: {activity_code} {slot_time} on {d}. Affected: {affected}")
    target_vid = "admin"
    if activity_code:
        act = get_activity(activity_code)
        if act and act.get("vendor_id"):
            target_vid = act["vendor_id"]
    await broadcast({"type": "slot_cancelled", "vendor_id": target_vid, "payload": {"affected": affected}})
    return {"status": "slot_cancelled", "affected_bookings": affected, "review_id": review["review_id"] if review else None}


# ---------- overview / reviews / enquiries / customers ----------

@app.get("/api/overview")
def api_overview(request: Request, vendor_id: Optional[str] = None):
    user = current_user(request)
    if user["role"] != "admin":
        vendor_id = user.get("vendor_id")
    vid = None if vendor_id in (None, "", "all") else vendor_id
    bookings = list_bookings(vid)
    vendors = list_vendors() if user["role"] == "admin" else [get_vendor(user.get("vendor_id"))]
    reviews = list_reviews(vid)
    today = resolve_date("today")
    today_rows = [b for b in bookings if b["date"] == today]
    return {
        "total_bookings": len(bookings),
        "total_revenue_paise": sum(b["gross_amount_paise"] for b in bookings if b.get("payment_status") not in ("rejected", "cancelled")),
        "active_vendors": len([v for v in vendors if v and v.get("status") == "Active"]),
        "today_tickets": len([t for t in list_tickets(vid) if t["date"] == today]),
        "pending_proof_count": len([b for b in bookings if b["payment_status"] == "pending_proof"]),
        "open_reviews": len([r for r in reviews if r["status"] == "open"]),
        "vendors": vendors,
        "bookings": bookings,
        "reviews": reviews,
    }


@app.get("/api/human-review")
def api_human_review(request: Request, vendor_id: Optional[str] = None, status: Optional[str] = None):
    user = current_user(request)
    if user["role"] != "admin":
        vendor_id = user.get("vendor_id")
    vid = None if vendor_id in (None, "", "all") else vendor_id
    return {"items": list_reviews(vid, status)}


@app.post("/api/human-review/{review_id}/resolve")
async def api_resolve_review(request: Request, review_id: str):
    user = current_user(request)
    if user["role"] != "admin":
        item = next((r for r in list_reviews(user.get("vendor_id")) if r["review_id"] == review_id), None)
        if not item:
            raise HTTPException(status_code=403, detail="Forbidden")
    item = resolve_review(review_id)
    if not item:
        raise HTTPException(status_code=404, detail="Review not found")
    await broadcast({"type": "review_resolved", "vendor_id": item.get("vendor_id"), "payload": item})
    return {"status": "resolved", "item": item}


@app.post("/api/enquiries")
async def api_create_enquiry(request: Request):
    user = current_user(request)
    body = await request.json()
    vid = body.get("vendor_id") or user.get("vendor_id")
    if user["role"] != "admin" and vid != user.get("vendor_id"):
        raise HTTPException(status_code=403, detail="Forbidden")
    from .db import create_enquiry
    rec = {
        "vendor_id": vid,
        "customer_name": body.get("customer_name", ""),
        "customer_phone": body.get("customer_phone"),
        "group_size": body.get("group_size", 0),
        "activity_code": body.get("activity_code"),
        "date": body.get("date"),
        "slot_time": body.get("slot_time"),
    }
    item = create_enquiry(rec)
    await broadcast({"type": "enquiry_created", "vendor_id": vid, "payload": item})
    return item

@app.get("/api/enquiries")
def api_list_enquiries(request: Request, vendor_id: Optional[str] = None):
    user = current_user(request)
    if user["role"] != "admin":
        vendor_id = user.get("vendor_id")
    vid = None if vendor_id in (None, "", "all") else vendor_id
    return {"items": list_enquiries(vid)}


@app.get("/api/customers/{phone}")
def api_customer_profile(request: Request, phone: str):
    user = current_user(request)
    c = get_customer(phone)
    if not c:
        return {"phone": phone, "name": None, "bookings": [], "group_sizes": []}
    vid = c.get("vendor_id")
    if user["role"] != "admin" and vid != user.get("vendor_id"):
        raise HTTPException(status_code=403, detail="Forbidden")
    all_bookings = list_bookings()
    past = [b for b in all_bookings if b["booking_id"] in (c.get("bookings") or [])]
    return {"phone": phone, "name": c["name"], "bookings": past, "group_sizes": c.get("group_sizes", [])}


@app.get("/api/settlements")
def api_settlements(request: Request, vendor_id: Optional[str] = None, target_date: str = "today", period: str = "daily", agent_name: str = ""):
    user = current_user(request)
    if user["role"] != "admin":
        vendor_id = user.get("vendor_id")
    an = agent_name if agent_name else None
    if vendor_id and vendor_id not in ("", "all"):
        return get_settlement_summary(vendor_id, target_date, period, an)
    totals = {
        "bookings_count": 0, "gross_sales_paise": 0, "gst_paise": 0,
        "discount_paise": 0, "agent_commission_paise": 0,
        "net_vendor_payout_paise": 0, "pending_balance_paise": 0,
    }
    for v in list_vendors():
        s = get_settlement_summary(v["vendor_id"], target_date, period, an)
        for k in totals:
            totals[k] += s.get(k, 0)
    return totals


# ---------- settings ----------

@app.get("/api/settings")
def api_get_settings(request: Request):
    require_role(request, "admin")
    provider, verified = get_setting("provider", "offline_stub")
    model_id, _ = get_setting("model_id", "whisper-1")
    demo_mode, _ = get_setting("demo_mode", os.getenv("DEMO_MODE", "false"))
    return {"provider": provider, "model_id": model_id, "demo_mode": demo_mode, "verified": verified}


@app.post("/api/settings/test-provider")
def api_test_provider(request: Request, provider: str = Form(...), model_id: str = Form(...)):
    require_role(request, "admin")
    set_setting("provider", provider, True)
    set_setting("model_id", model_id, True)
    return {"status": "ok", "provider": provider, "model_id": model_id}


# ---------- ai / rag / agents ----------

class AiChatRequest(BaseModel):
    message: str
    history: Optional[List[dict]] = None
    vendor_id: Optional[str] = None


@app.get("/api/ai/status")
def api_ai_status(request: Request):
    current_user(request)
    return {
        "providers": [p[0] for p in llm_mod.get_provider_chain()],
        "available": llm_mod.is_available(),
        "ollama_models": [],
    }


@app.post("/api/ai/chat")
async def api_ai_chat(request: Request, req: AiChatRequest):
    user = current_user(request)
    vendor_id = user.get("vendor_id")
    if user["role"] == "admin" and req.vendor_id:
        vendor_id = req.vendor_id
    if user["role"] == "admin" and not vendor_id:
        vendor_id = "V_RISH_01"
    ctx = {"vendor_id": vendor_id, "admin": user["role"] == "admin", "user_id": user["id"]}
    result = agents_mod.run_agent(req.message, ctx, req.history or [])
    await broadcast({"type": "ai_chat", "vendor_id": vendor_id, "payload": result})
    return result


@app.post("/api/ai/voice")
async def api_ai_voice(request: Request, audio: UploadFile = File(...), vendor_id: Optional[str] = Form(None)):
    user = current_user(request)
    vid = user.get("vendor_id")
    if user["role"] == "admin" and vendor_id:
        vid = vendor_id
    if user["role"] == "admin" and not vid:
        vid = "V_RISH_01"
    content = await audio.read()
    transcript = transcribe_audio_bytes(audio.filename or "note.webm", content)
    if not transcript:
        raise HTTPException(status_code=400, detail="Transcription failed")
    ctx = {"vendor_id": vid, "admin": user["role"] == "admin", "user_id": user["id"]}
    result = agents_mod.run_agent(transcript, ctx)
    result["transcript"] = transcript
    await broadcast({"type": "ai_voice", "vendor_id": vid, "payload": result})
    return result


@app.get("/api/rag/documents")
def api_rag_docs(request: Request):
    user = current_user(request)
    vid = None if user["role"] == "admin" else user.get("vendor_id")
    return {"documents": list_documents(vid)}


@app.post("/api/rag/ingest")
async def api_rag_ingest(request: Request):
    user = current_user(request)
    body = await request.json()
    title = body.get("title") or "Untitled"
    content = body.get("content") or ""
    if not content.strip():
        raise HTTPException(status_code=400, detail="content required")
    res = ingest_document(title, content, body.get("source", "manual"), user.get("vendor_id"))
    await broadcast({"type": "rag_ingested", "vendor_id": user.get("vendor_id"), "payload": res})
    return res


@app.post("/api/rag/query")
async def api_rag_query(request: Request):
    user = current_user(request)
    body = await request.json()
    q = body.get("query") or ""
    if not q.strip():
        raise HTTPException(status_code=400, detail="query required")
    vid = None if user["role"] == "admin" else user.get("vendor_id")
    hits = retrieve(q, body.get("top_k", 5), vid)
    # generate answer with context
    context = "\n---\n".join(h["content"] for h in hits)
    try:
        res = llm_mod.chat_completion([
            {"role": "system", "content": "Answer the user using the provided context. If not in context, say so."},
            {"role": "user", "content": f"Context:\n{context}\n\nQuestion: {q}"},
        ], temperature=0.2)
        answer = res.get("content", "")
        provider = res.get("provider")
    except Exception as e:
        answer = "LLM unavailable: " + str(e)
        provider = None
    return {"query": q, "answer": answer, "provider": provider, "hits": hits}


@app.delete("/api/rag/documents/{doc_id}")
async def api_rag_delete(request: Request, doc_id: str):
    user = current_user(request)
    vid = None if user["role"] == "admin" else user.get("vendor_id")
    ok = delete_document(doc_id, vid)
    if not ok:
        raise HTTPException(status_code=403, detail="Forbidden")
    return {"status": "deleted", "doc_id": doc_id}


# ---------- websocket assistant ----------

@app.websocket("/ws/assistant")
async def ws_assistant(websocket: WebSocket):
    await websocket.accept()
    # auth via cookie
    sid = websocket.cookies.get("session_id")
    from .db import get_session
    sess = get_session(sid)
    if not sess:
        await websocket.send_json({"type": "error", "detail": "Not authenticated"})
        await websocket.close(code=4401)
        return
    user = sess["user"]
    vendor_id = user.get("vendor_id")
    vendor_override = None
    try:
        while True:
            data = await websocket.receive_json()
            kind = data.get("type")
            if kind == "init":
                vendor_override = data.get("vendor_id") if user["role"] == "admin" else None
                await websocket.send_json({"type": "ready", "user": {"id": user["id"], "role": user["role"], "vendor_id": vendor_id}})
                continue
            if kind == "text":
                msg = data.get("message") or ""
                vid = vendor_id
                if user["role"] == "admin" and (vendor_override or data.get("vendor_id")):
                    vid = vendor_override or data.get("vendor_id")
                if user["role"] == "admin" and vid in (None, "", "admin"):
                    resp = handle_admin_command(msg)
                else:
                    resp = handle_vendor_command(vid, msg)
                await websocket.send_json({"type": "reply", "payload": resp.model_dump()})
                try:
                    await broadcast({"type": "copilot", "vendor_id": vid, "payload": resp.model_dump()})
                except Exception:
                    pass
                continue
            if kind == "audio":
                import base64
                b64 = data.get("data") or ""
                try:
                    content = base64.b64decode(b64)
                except Exception:
                    await websocket.send_json({"type": "error", "detail": "bad audio"})
                    continue
                transcript = transcribe_audio_bytes(data.get("filename") or "note.webm", content)
                demo_mode = os.getenv("DEMO_MODE", "false").lower() == "true"
                if not transcript and not demo_mode:
                    await websocket.send_json({"type": "error", "detail": "Transcription failed"})
                    continue
                vid = vendor_id
                if user["role"] == "admin" and (vendor_override or data.get("vendor_id")):
                    vid = vendor_override or data.get("vendor_id")
                if user["role"] == "admin" and vid in (None, "", "admin"):
                    resp = handle_admin_command(transcript)
                else:
                    resp = handle_vendor_command(vid, transcript)
                if demo_mode and transcript == "Bhai kal 10 baje 4 log 16km rafting ke add kar do, payment screenshot bhej raha hoon":
                    resp.demo_transcript = True
                await websocket.send_json({"type": "transcript", "text": transcript, "demo": resp.demo_transcript})
                await websocket.send_json({"type": "reply", "payload": resp.model_dump()})
                continue
            if kind == "confirm_booking":
                # delegate to REST logic? Just acknowledge
                await websocket.send_json({"type": "info", "detail": "Use REST /api/bookings/confirm"})
                continue
            await websocket.send_json({"type": "error", "detail": "unknown type"})
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"type": "error", "detail": str(e)})
        except Exception:
            pass


# ---------- sse ----------

@app.get("/api/stream/events")
async def api_stream_events(request: Request):
    user = current_user(request)
    vid = user.get("vendor_id") if user["role"] != "admin" else None
    return StreamingResponse(event_stream(vid), media_type="text/event-stream")