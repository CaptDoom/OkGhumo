import io
import os
import re
from typing import Optional

from openai import OpenAI

from .models import VendorIntent, ExtractedCommand, CopilotResponse
from .db import (
    get_activity,
    resolve_date,
    booked_pax,
    get_settlement_summary,
    list_bookings,
    get_booking,
    create_booking,
    update_booking,
    create_ticket,
    create_review,
    resolve_reviews_for_booking,
    list_reviews,
    next_booking_id,
    next_ticket_id,
)
from .guardrails import validate_booking_command, validate_video_send


def transcribe_audio_bytes(filename: str, content: bytes) -> str:
    api_key = os.getenv("OPENAI_API_KEY")
    demo_mode = os.getenv("DEMO_MODE", "false").lower() == "true"
    if api_key:
        try:
            client = OpenAI(api_key=api_key)
            f = io.BytesIO(content)
            f.name = filename or "audio.webm"
            resp = client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                prompt="Hinglish adventure activity vendor voice note: rafting, bungee, bookings, settlement",
            )
            return resp.text
        except Exception:
            pass
    if demo_mode:
        return "Bhai kal 10 baje 4 log 16km rafting ke add kar do, payment screenshot bhej raha hoon"
    return ""


def _detect_activity(text: str) -> Optional[str]:
    low = text.lower()
    if "16km" in low or "16 km" in low or "shivpuri" in low:
        return "RAFT_16KM"
    if "12km" in low or "12 km" in low or "brahmpuri" in low:
        return "RAFT_12KM"
    if "bungee" in low or "117m" in low or "117 m" in low:
        return "BUNGEE_117M"
    if "giant swing" in low or "swing" in low:
        return "GIANT_SWING"
    if "rafting" in low or "raft" in low:
        return "RAFT_16KM"
    return None


def _detect_pax(text: str) -> Optional[int]:
    m = re.search(r"(\d+)\s*(log|pax|people|person|logon|aadmi)", text.lower())
    if m:
        return int(m.group(1))
    return None


def _detect_slot(text: str) -> Optional[str]:
    low = text.lower()
    m = re.search(r"(\d{1,2}):(\d{2})", low)
    if m:
        h = int(m.group(1))
        mm = m.group(2)
        return f"{h:02d}:{mm}"
    m = re.search(r"(\d{1,2})\s*baje", low)
    if m:
        h = int(m.group(1))
        if h == 6:
            return "18:00"
        return f"{h:02d}:00"
    return None


def _detect_date(text: str) -> Optional[str]:
    low = text.lower()
    if "kal" in low or "tomorrow" in low:
        return "tomorrow"
    if "aaj" in low or "today" in low:
        return "today"
    m = re.search(r"\d{4}-\d{2}-\d{2}", low)
    if m:
        return m.group(0)
    return None


def _detect_payment(text: str) -> str:
    low = text.lower()
    if "cash" in low:
        return "paid_cash"
    if "upi" in low or "paid" in low:
        return "paid_upi"
    if "partial" in low:
        return "partial"
    return "pending_proof"


def _detect_payment_method(text: str) -> str:
    low = text.lower()
    if "cash" in low:
        return "CASH"
    if "card" in low:
        return "CARD"
    if "bank" in low or "transfer" in low:
        return "BANK_TRANSFER"
    return "UPI"


def _detect_agent(text: str) -> str:
    low = text.lower()
    if "tapovan travels" in low or "tapovan" in low or "agent" in low:
        return "Tapovan Travels"
    return "Direct Walk-in"


MEDICAL_KEYWORDS = ["medical", "heart", "blood pressure", "bp", "asthma", "pregnant", "injury", "doctor", "medicine"]


def parse_hinglish_deterministic(text: str) -> ExtractedCommand:
    low = text.lower()
    if any(k in low for k in MEDICAL_KEYWORDS):
        return ExtractedCommand(
            intent=VendorIntent.UNKNOWN,
            confidence=0.2,
            raw_hinglish=text,
        )
    settlement_kws = ["settlement", "payout", "hisaab", "kamai", "aaj ka total", "total"]
    if any(k in low for k in settlement_kws):
        return ExtractedCommand(
            intent=VendorIntent.CHECK_SETTLEMENT,
            date_label=_detect_date(text) or "today",
            confidence=0.9,
            raw_hinglish=text,
        )
    if "video" in low:
        m = re.search(r"okg-\d+", low)
        bid = m.group(0).upper() if m else None
        return ExtractedCommand(
            intent=VendorIntent.SEND_VIDEO,
            confidence=0.9,
            raw_hinglish=text,
            customer_name=bid or "",
        )
    if "cancel" in low and ("slot" in low or "weather" in low or "river" in low):
        return ExtractedCommand(
            intent=VendorIntent.CANCEL_SLOT_ALERT,
            activity_code=_detect_activity(text),
            date_label=_detect_date(text),
            slot_time=_detect_slot(text),
            confidence=0.85,
            raw_hinglish=text,
        )
    slot_kws = ["seat", "slot", "khali", "available"]
    if any(k in low for k in slot_kws):
        return ExtractedCommand(
            intent=VendorIntent.CHECK_SLOTS,
            activity_code=_detect_activity(text),
            date_label=_detect_date(text),
            confidence=0.85,
            raw_hinglish=text,
        )
    booking_kws = ["add", "book", "daal do", "dal do", "entry", "log"]
    if any(k in low for k in booking_kws):
        return ExtractedCommand(
            intent=VendorIntent.CREATE_BOOKING,
            activity_code=_detect_activity(text),
            pax_count=_detect_pax(text),
            date_label=_detect_date(text),
            slot_time=_detect_slot(text),
            customer_name="Walk-in Guest",
            agent_name=_detect_agent(text),
            payment_status=_detect_payment(text),
            payment_method=_detect_payment_method(text),
            confidence=0.85,
            raw_hinglish=text,
        )
    return ExtractedCommand(
        intent=VendorIntent.UNKNOWN,
        confidence=0.2,
        raw_hinglish=text,
    )


def _enqueue_review(vendor_id, booking_id, category, message):
    return create_review(vendor_id, booking_id, category, message)


def handle_vendor_command(vendor_id: str, text: str) -> CopilotResponse:
    cmd = parse_hinglish_deterministic(text)
    intent = cmd.intent

    if any(k in text.lower() for k in MEDICAL_KEYWORDS):
        _enqueue_review(vendor_id, None, "medical_edge_case", text)
        return CopilotResponse(
            transcript=text,
            intent=VendorIntent.UNKNOWN,
            status="needs_human",
            reply_hinglish="Medical / eligibility question hai. Rishikesh ops team ko escalate kar raha hoon.",
            data=None,
        )

    if intent == VendorIntent.CHECK_SETTLEMENT:
        target_date = resolve_date(cmd.date_label or "today")
        summary = get_settlement_summary(vendor_id, target_date, "daily")
        reply = (f"{target_date} ka settlement: {summary['bookings_count']} bookings, "
                 f"gross {summary['gross_sales_paise']} paise, gst {summary['gst_paise']} paise, "
                 f"discount {summary['discount_paise']} paise, agent comm {summary['agent_commission_paise']} paise, "
                 f"net payout {summary['net_vendor_payout_paise']} paise, pending {summary['pending_balance_paise']} paise.")
        return CopilotResponse(
            transcript=text,
            intent=intent,
            status="info",
            reply_hinglish=reply,
            data=summary,
        )

    if intent == VendorIntent.CHECK_SLOTS:
        target_date = resolve_date(cmd.date_label) if cmd.date_label else resolve_date("today")
        acts = [cmd.activity_code] if cmd.activity_code and get_activity(cmd.activity_code) else [a["activity_code"] for a in list_activities(vendor_id)]
        data = {}
        for ac in acts:
            info = get_activity(ac)
            if not info:
                continue
            slots_info = []
            for s in info["slots"]:
                bp = booked_pax(ac, target_date, s, vendor_id)
                slots_info.append({"slot": s, "booked_pax": bp, "remaining": info["max_slot_pax"] - bp})
            data[ac] = {"name": info["name"], "slots": slots_info,
                        "mrp_paise": info["mrp_paise"], "discounted_paise": info["discounted_paise"], "b2b_paise": info["b2b_paise"],
                        "pickup": info["pickup_location"], "spot": info["spot_location"]}
        reply = "Available slots check kar liya. Details data mein hain."
        return CopilotResponse(
            transcript=text,
            intent=intent,
            status="info",
            reply_hinglish=reply,
            data=data,
        )

    if intent == VendorIntent.CREATE_BOOKING:
        ok, msg, computed = validate_booking_command(cmd, vendor_id)
        if not ok:
            return CopilotResponse(
                transcript=text,
                intent=intent,
                status="blocked",
                reply_hinglish=msg,
                data=None,
            )
        act = get_activity(cmd.activity_code)
        draft = {
            "pricing_tier": computed["pricing_tier"],
            "activity_code": cmd.activity_code,
            "activity_name": act["name"],
            "date": computed["date"],
            "slot_time": cmd.slot_time,
            "pax_count": cmd.pax_count,
            "agent_name": computed["agent_name"],
            "customer_name": cmd.customer_name,
            "payment_status": cmd.payment_status,
            "payment_method": cmd.payment_method,
            "base_amount_paise": computed["base_amount_paise"],
            "discount_paise": computed["discount_paise"],
            "gst_paise": computed["gst_paise"],
            "gross_amount_paise": computed["gross_amount_paise"],
            "advance_pct": computed["advance_pct"],
            "advance_paid_paise": computed["advance_paid_paise"],
            "balance_due_paise": computed["balance_due_paise"],
            "agent_commission_paise": computed["agent_commission_paise"],
            "vendor_net_payout_paise": computed["vendor_net_payout_paise"],
            "needs_review": computed["needs_review"],
            "pickup_location": act["pickup_location"],
            "spot_location": act["spot_location"],
        }
        reply = (f"Draft ready: {cmd.pax_count} pax {cmd.activity_code} at {cmd.slot_time}. "
                 f"Tier {computed['pricing_tier']}, gross {computed['gross_amount_paise']} paise, "
                 f"discount {computed['discount_paise']} paise, gst {computed['gst_paise']} paise, "
                 f"balance due {computed['balance_due_paise']} paise. Confirm to save.")
        return CopilotResponse(
            transcript=text,
            intent=intent,
            status="draft",
            reply_hinglish=reply,
            data=draft,
        )

    if intent == VendorIntent.SEND_VIDEO:
        bid = cmd.customer_name
        if not bid or not bid.startswith("OKG"):
            m = re.search(r"okg-\d+", text.lower())
            bid = m.group(0).upper() if m else None
        booking = get_booking(bid) if bid else None
        ok, msg = validate_video_send(booking) if booking else (False, "Booking not found.")
        if not ok:
            return CopilotResponse(
                transcript=text,
                intent=intent,
                status="blocked",
                reply_hinglish=msg,
                data=booking,
            )
        update_booking(bid, video_sent=True)
        booking = get_booking(bid)
        act = get_activity(booking["activity_code"]) if booking else None
        payload = {"booking": booking, "video_url": act.get("video_url") if act else None}
        return CopilotResponse(
            transcript=text,
            intent=intent,
            status="confirmed",
            reply_hinglish=f"Video sent for {bid}. Customer notified.",
            data=payload,
        )

    if intent == VendorIntent.CANCEL_SLOT_ALERT:
        _enqueue_review(vendor_id, None, "weather_reschedule",
                        f"Weather/river alert for {cmd.activity_code} {cmd.slot_time} on {cmd.date_label}")
        return CopilotResponse(
            transcript=text,
            intent=intent,
            status="info",
            reply_hinglish="Slot cancellation alert raised. Ops team notified, review queued.",
            data={"activity_code": cmd.activity_code, "slot_time": cmd.slot_time},
        )

    _enqueue_review(vendor_id, None, "unanswered_query", text)
    return CopilotResponse(
        transcript=text,
        intent=VendorIntent.UNKNOWN,
        status="needs_human",
        reply_hinglish="Samajh nahi aaya. Rishikesh ops team ko escalate kar raha hoon.",
        data=None,
    )


def handle_admin_command(text: str) -> CopilotResponse:
    t = text.lower()
    bookings = list_bookings()
    if "reject" in t:
        m = re.search(r"okg-\d+", t)
        if m:
            bid = m.group(0).upper()
            booking = get_booking(bid)
            if booking:
                update_booking(bid, payment_status="rejected", needs_review=True)
                _enqueue_review(booking["vendor_id"], bid, "payment_proof", f"Payment rejected for {bid}")
                return CopilotResponse(
                    transcript=text,
                    intent=VendorIntent.UNKNOWN,
                    status="confirmed",
                    reply_hinglish=f"Admin rejected: {bid} payment marked rejected. Seats released.",
                    data=get_booking(bid),
                )
        return CopilotResponse(
            transcript=text,
            intent=VendorIntent.UNKNOWN,
            status="blocked",
            reply_hinglish="Booking ID missing. Example: 'Reject OKG-1003'.",
        )

    if "approve" in t or "verify" in t:
        m = re.search(r"okg-\d+", t)
        if m:
            bid = m.group(0).upper()
            booking = get_booking(bid)
            if booking:
                update_booking(bid, payment_status="paid_upi", needs_review=False,
                               advance_paid_paise=booking["gross_amount_paise"], balance_due_paise=0)
                resolve_reviews_for_booking(bid)
                return CopilotResponse(
                    transcript=text,
                    intent=VendorIntent.UNKNOWN,
                    status="confirmed",
                    reply_hinglish=f"Admin verified: {bid} payment approved (paid_upi). Ledger & vendor payout updated.",
                    data=get_booking(bid),
                )
        return CopilotResponse(
            transcript=text,
            intent=VendorIntent.UNKNOWN,
            status="blocked",
            reply_hinglish="Booking ID missing. Example: 'Approve OKG-1003'.",
        )

    if "pending" in t or "proof" in t:
        pending = [b["booking_id"] for b in bookings if b["payment_status"] == "pending_proof"]
        return CopilotResponse(
            transcript=text,
            intent=VendorIntent.UNKNOWN,
            status="info",
            reply_hinglish=f"{len(pending)} bookings pending proof verification: {', '.join(pending) or 'None'}.",
            data={"pending_ids": pending},
        )

    if "cancel" in t:
        act_code = None
        low = t
        if "16km" in low or "16 km" in low or "shivpuri" in low:
            act_code = "RAFT_16KM"
        elif "12km" in low or "12 km" in low or "brahmpuri" in low:
            act_code = "RAFT_12KM"
        elif "bungee" in low or "117m" in low:
            act_code = "BUNGEE_117M"
        elif "swing" in low:
            act_code = "GIANT_SWING"
        slot = None
        m = re.search(r"(\d{1,2}):(\d{2})", low)
        if m:
            slot = f"{int(m.group(1)):02d}:{m.group(2)}"
        else:
            m = re.search(r"(\d{1,2})\s*baje", low)
            if m:
                h = int(m.group(1))
                slot = "18:00" if h == 6 else f"{h:02d}:00"
        date_label = "tomorrow" if ("kal" in low or "tomorrow" in low) else "today"
        d = resolve_date(date_label)
        affected = []
        if act_code:
            affected = [b["booking_id"] for b in bookings
                        if b["activity_code"] == act_code and b["date"] == d
                        and (slot is None or b["slot_time"] == slot)]
            for bid in affected:
                update_booking(bid, needs_review=True)
            _enqueue_review("admin", None, "weather_reschedule",
                            f"Slot cancelled: {act_code} {slot} on {d}. Affected: {affected}")
        return CopilotResponse(
            transcript=text,
            intent=VendorIntent.UNKNOWN,
            status="info",
            reply_hinglish=f"Slot cancelled: {len(affected)} bookings flagged for mass reschedule/refund.",
            data={"affected_bookings": affected},
        )

    gross = sum(b["gross_amount_paise"] for b in bookings)
    comm = sum(b["agent_commission_paise"] for b in bookings)
    pending = len([b for b in bookings if b["payment_status"] == "pending_proof"])
    return CopilotResponse(
        transcript=text,
        intent=VendorIntent.UNKNOWN,
        status="info",
        reply_hinglish=f"Global OkGhumo Snapshot: {len(bookings)} total bookings, Gross {gross} paise, Agent Commission {comm} paise, Pending proofs {pending}.",
        data={"total_bookings": len(bookings), "gross_paise": gross, "commission_paise": comm, "pending": pending},
    )