from datetime import date
from typing import Tuple

from .db import get_activity, resolve_date, booked_pax


def validate_booking_command(cmd, vendor_id=None) -> Tuple[bool, str, dict]:
    if not cmd.activity_code:
        return False, "Activity code missing ya invalid hai.", {}
    act = get_activity(cmd.activity_code)
    if not act:
        return False, "Activity code missing ya invalid hai.", {}
    if cmd.pax_count is None or cmd.pax_count < 1:
        return False, "Pax count missing ya invalid hai.", {}
    if not cmd.date_label:
        return False, "Date missing hai.", {}
    if cmd.date_label.lower() not in ("today", "aaj", "tomorrow", "kal", "parso", "parson"):
        try:
            date.fromisoformat(cmd.date_label)
        except ValueError:
            return False, "Date missing ya invalid hai.", {}
    if not cmd.slot_time:
        return False, "Slot missing hai.", {}
    if cmd.slot_time not in act["slots"]:
        return False, f"Slot {cmd.slot_time} invalid/closed hai. Valid slots: {act['slots']}", {}
    target_date = resolve_date(cmd.date_label)
    bp = booked_pax(cmd.activity_code, target_date, cmd.slot_time, vendor_id)
    if cmd.pax_count > (act["max_slot_pax"] - bp):
        return False, f"Capacity full. Available {act['max_slot_pax'] - bp}, requested {cmd.pax_count}.", {}

    agent_name = getattr(cmd, "agent_name", None) or "Direct Walk-in"
    if agent_name != "Direct Walk-in":
        pricing_tier = "B2B"
        unit_price_paise = act["b2b_paise"]
    else:
        pricing_tier = "Discounted"
        unit_price_paise = act["discounted_paise"]

    base_amount_paise = unit_price_paise * cmd.pax_count
    if cmd.pax_count >= 10:
        discount_rate = 0.10
    elif cmd.pax_count >= 6:
        discount_rate = 0.05
    else:
        discount_rate = 0.0
    discount_paise = int(base_amount_paise * discount_rate)
    subtotal_paise = base_amount_paise - discount_paise
    gst_paise = int(subtotal_paise * act["gst_pct"])
    gross_paise = subtotal_paise + gst_paise

    payment_status = cmd.payment_status or "pending_proof"
    advance_pct = act["advance_pct"]
    if payment_status in ("paid_upi", "paid_cash"):
        advance_paid_paise = gross_paise
    elif payment_status == "partial":
        advance_paid_paise = int(gross_paise * advance_pct)
    else:
        advance_paid_paise = 0
    balance_due_paise = gross_paise - advance_paid_paise

    if agent_name != "Direct Walk-in":
        agent_commission_paise = int(gross_paise * act["commission_pct"])
    else:
        agent_commission_paise = 0
    vendor_net_payout_paise = gross_paise - agent_commission_paise

    needs_review = (payment_status == "pending_proof")

    return True, "OK", {
        "pricing_tier": pricing_tier,
        "agent_name": agent_name,
        "base_amount_paise": base_amount_paise,
        "discount_paise": discount_paise,
        "gst_paise": gst_paise,
        "gross_amount_paise": gross_paise,
        "advance_pct": advance_pct,
        "advance_paid_paise": advance_paid_paise,
        "balance_due_paise": balance_due_paise,
        "agent_commission_paise": agent_commission_paise,
        "vendor_net_payout_paise": vendor_net_payout_paise,
        "needs_review": needs_review,
        "date": target_date,
    }


def validate_video_send(booking: dict) -> Tuple[bool, str]:
    if not booking:
        return False, "Booking not found."
    if booking.get("payment_status") == "pending_proof":
        return False, "Payment proof pending. Video send blocked."
    if booking.get("balance_due_paise", 0) != 0:
        return False, f"Balance due {booking.get('balance_due_paise', 0)} paise. Clear dues before sending video."
    return True, "OK"