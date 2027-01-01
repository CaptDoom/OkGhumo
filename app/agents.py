import json
import logging
from typing import Any, Dict, List, Optional

from . import llm
from .agent import transcribe_audio_bytes, handle_vendor_command, handle_admin_command
from .db import (
    list_bookings, get_booking, list_activities, get_activity, get_settlement_summary,
    list_reviews, create_review, update_booking, resolve_reviews_for_booking,
    list_vendors, get_vendor,
)
from .rag import retrieve, ingest_document, list_documents
from .guardrails import validate_video_send

logger = logging.getLogger("okghumo.agents")

TOOLS = [
    {"type": "function", "function": {"name": "list_bookings", "description": "List bookings, optionally filtered by vendor_id", "parameters": {"type": "object", "properties": {"vendor_id": {"type": "string"}}, "required": []}}},
    {"type": "function", "function": {"name": "get_booking", "description": "Get a booking by id", "parameters": {"type": "object", "properties": {"booking_id": {"type": "string"}}, "required": ["booking_id"]}}},
    {"type": "function", "function": {"name": "approve_payment", "description": "Approve payment for a booking", "parameters": {"type": "object", "properties": {"booking_id": {"type": "string"}}, "required": ["booking_id"]}}},
    {"type": "function", "function": {"name": "reject_payment", "description": "Reject payment for a booking", "parameters": {"type": "object", "properties": {"booking_id": {"type": "string"}}, "required": ["booking_id"]}}},
    {"type": "function", "function": {"name": "send_video", "description": "Send safety video for a booking if eligible", "parameters": {"type": "object", "properties": {"booking_id": {"type": "string"}}, "required": ["booking_id"]}}},
    {"type": "function", "function": {"name": "confirm_action", "description": "Execute a previously requested admin action after user confirmation", "parameters": {"type": "object", "properties": {"action": {"type": "string"}, "booking_id": {"type": "string"}, "activity_code": {"type": "string"}, "target_date": {"type": "string"}, "slot_time": {"type": "string"}}, "required": ["action"]}}},
    {"type": "function", "function": {"name": "cancel_slot", "description": "Cancel a slot and flag affected bookings", "parameters": {"type": "object", "properties": {"activity_code": {"type": "string"}, "target_date": {"type": "string"}, "slot_time": {"type": "string"}}, "required": ["activity_code", "target_date", "slot_time"]}}},
    {"type": "function", "function": {"name": "get_settlement", "description": "Get settlement summary for a vendor/date", "parameters": {"type": "object", "properties": {"vendor_id": {"type": "string"}, "target_date": {"type": "string"}}, "required": ["vendor_id"]}}},
    {"type": "function", "function": {"name": "list_reviews", "description": "List open human review items", "parameters": {"type": "object", "properties": {"vendor_id": {"type": "string"}, "status": {"type": "string"}}, "required": []}}},
    {"type": "function", "function": {"name": "rag_search", "description": "Search knowledge base / documents", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "top_k": {"type": "integer"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "list_activities", "description": "List activities for a vendor", "parameters": {"type": "object", "properties": {"vendor_id": {"type": "string"}}, "required": []}}},
]


def _exec_tool(name: str, args: Dict[str, Any], context: Dict[str, Any]) -> Any:
    vid = context.get("vendor_id")
    admin = context.get("admin", False)
    if name == "list_bookings":
        v = args.get("vendor_id") or (None if admin else vid)
        return list_bookings(v)
    if name == "get_booking":
        b = get_booking(args["booking_id"])
        if b and not admin and b.get("vendor_id") != vid:
            return {"error": "forbidden"}
        return b
    if name == "approve_payment":
        if not admin:
            return {"error": "admin only"}
        b = get_booking(args["booking_id"])
        if not b:
            return {"error": "not found"}
        return {"status": "needs_confirm", "action": "approve_payment", "booking_id": args["booking_id"]}
    if name == "reject_payment":
        if not admin:
            return {"error": "admin only"}
        b = get_booking(args["booking_id"])
        if not b:
            return {"error": "not found"}
        return {"status": "needs_confirm", "action": "reject_payment", "booking_id": args["booking_id"]}
    if name == "send_video":
        b = get_booking(args["booking_id"])
        if not b or (not admin and b.get("vendor_id") != vid):
            return {"error": "not found/forbidden"}
        ok, msg = validate_video_send(b)
        if not ok:
            return {"error": msg}
        creds = bool(os.getenv("VIDEO_API_KEY") or os.getenv("TWILIO_ACCOUNT_SID") or os.getenv("SENDGRID_API_KEY"))
        if not creds:
            return {"status": "queued (not sent)", "booking": b}
        update_booking(args["booking_id"], video_sent=True)
        return get_booking(args["booking_id"])
    if name == "confirm_action":
        action = args.get("action")
        if action == "approve_payment":
            bid = args.get("booking_id")
            b = get_booking(bid)
            if not b:
                return {"error": "not found"}
            update_booking(bid, payment_status="paid_upi", needs_review=False,
                           advance_paid_paise=b["gross_amount_paise"], balance_due_paise=0)
            resolve_reviews_for_booking(bid)
            return get_booking(bid)
        if action == "reject_payment":
            bid = args.get("booking_id")
            b = get_booking(bid)
            if not b:
                return {"error": "not found"}
            update_booking(bid, payment_status="rejected", needs_review=True)
            create_review(b["vendor_id"], bid, "payment_proof", f"Payment rejected for {bid}")
            return get_booking(bid)
        if action == "cancel_slot":
            from .db import resolve_date
            d = resolve_date(args.get("target_date") or "today")
            affected = [b["booking_id"] for b in list_bookings()
                        if b["activity_code"] == args.get("activity_code") and b["date"] == d and b["slot_time"] == args.get("slot_time")]
            for bid in affected:
                update_booking(bid, needs_review=True)
            create_review("admin", None, "weather_reschedule", f"Slot cancelled: {args.get('activity_code')} {args.get('slot_time')} on {d}. Affected: {affected}")
            return {"affected": affected, "date": d}
        return {"error": "unknown action"}
    if name == "cancel_slot":
        from .db import resolve_date
        d = resolve_date(args["target_date"])
        affected = [b["booking_id"] for b in list_bookings()
                    if b["activity_code"] == args["activity_code"] and b["date"] == d and b["slot_time"] == args["slot_time"]]
        return {"status": "needs_confirm", "action": "cancel_slot", "affected": affected, "date": d,
                "activity_code": args["activity_code"], "slot_time": args["slot_time"]}
    if name == "get_settlement":
        v = args["vendor_id"]
        if not admin and v != vid:
            return {"error": "forbidden"}
        from .db import resolve_date
        d = resolve_date(args.get("target_date") or "today")
        return get_settlement_summary(v, d, "daily")
    if name == "list_reviews":
        v = args.get("vendor_id") or (None if admin else vid)
        vidf = None if v in (None, "", "all") else v
        from .db import list_reviews as lr
        return lr(vidf, args.get("status"))
    if name == "rag_search":
        return retrieve(args["query"], args.get("top_k", 5), vid if not admin else args.get("vendor_id"))
    if name == "list_activities":
        v = args.get("vendor_id") or (None if admin else vid)
        from .db import list_activities as la
        return la(None if v in (None, "", "all") else v)
    return {"error": f"unknown tool {name}"}


def run_agent(message: str, context: Dict[str, Any], history: Optional[List[Dict]] = None, max_steps: int = 6) -> Dict[str, Any]:
    history = list(history or [])
    system = (
        "You are OkGhumo AI operations agent for an adventure-activity vendor platform. "
        "You can inspect bookings, approve/reject payments, send safety videos, cancel slots, "
        "check settlements, list reviews, search the knowledge base (RAG), and list activities. "
        "Always explain what you did in Hinglish-friendly English. Use tools when needed. "
        "Never fabricate data; only act via tools. Vendor scope is enforced server-side."
    )
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": message}]
    steps = []
    for _ in range(max_steps):
        try:
            res = llm.chat_completion(messages, tools=TOOLS, temperature=0.2)
        except Exception as e:
            return {"error": str(e), "steps": steps, "provider": None}
        if res.get("tool_calls"):
            messages.append({"role": "assistant", "content": res.get("content") or "", "tool_calls": [
                {"id": tc["id"], "type": "function", "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"])}}
                for tc in res["tool_calls"]
            ]})
            for tc in res["tool_calls"]:
                out = _exec_tool(tc["name"], tc["arguments"], context)
                steps.append({"tool": tc["name"], "args": tc["arguments"], "result": out})
                messages.append({"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(out, default=str)[:4000]})
            continue
        # final
        return {
            "provider": res.get("provider"),
            "model": res.get("model"),
            "reply": res.get("content") or "",
            "steps": steps,
        }
    return {"provider": None, "reply": "Max steps reached.", "steps": steps}
