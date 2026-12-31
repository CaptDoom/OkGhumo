from enum import Enum
from typing import Optional, List

from pydantic import BaseModel, Field


class UserRole(str, Enum):
    VENDOR = "vendor"
    ADMIN = "admin"


class AdminIntent(str, Enum):
    APPROVE_PAYMENT = "approve_payment"
    REJECT_PAYMENT = "reject_payment"
    CANCEL_SLOT = "cancel_slot"
    GLOBAL_SUMMARY = "global_summary"
    LIST_PENDING = "list_pending"
    UNKNOWN = "unknown"


class VendorIntent(str, Enum):
    CREATE_BOOKING = "CREATE_BOOKING"
    CHECK_SETTLEMENT = "CHECK_SETTLEMENT"
    CHECK_SLOTS = "CHECK_SLOTS"
    SEND_VIDEO = "SEND_VIDEO"
    CANCEL_SLOT_ALERT = "CANCEL_SLOT_ALERT"
    UNKNOWN = "UNKNOWN"


class PaymentMethod(str, Enum):
    UPI = "UPI"
    CASH = "CASH"
    CARD = "CARD"
    BANK_TRANSFER = "BANK_TRANSFER"


class ExtractedCommand(BaseModel):
    intent: VendorIntent
    activity_code: Optional[str] = None
    booking_id: Optional[str] = None
    pax_count: Optional[int] = Field(default=None, ge=1, le=40)
    date_label: Optional[str] = None
    slot_time: Optional[str] = None
    customer_name: str = "Walk-in Guest"
    customer_phone: Optional[str] = None
    agent_name: str = "Direct Walk-in"
    payment_status: str = "pending_proof"
    payment_method: str = "UPI"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    raw_hinglish: str = ""


class BookingRecord(BaseModel):
    booking_id: str
    ticket_id: Optional[str] = None
    vendor_id: str
    agent_name: str
    customer_name: str
    customer_phone: Optional[str] = None
    activity_code: str
    date: str
    slot_time: str
    pax_count: int
    pricing_tier: str
    base_amount_paise: int
    discount_paise: int
    gst_paise: int
    gross_amount_paise: int
    advance_pct: float
    advance_paid_paise: int
    balance_due_paise: int
    agent_commission_paise: int
    vendor_net_payout_paise: int
    payment_method: str
    payment_status: str
    video_sent: bool = False
    needs_review: bool = False
    idempotency_key: Optional[str] = None


class TicketRecord(BaseModel):
    ticket_id: str
    booking_id: str
    vendor_id: str
    customer_name: str
    activity_code: str
    date: str
    slot_time: str
    pax_count: int
    pickup_location: str
    spot_location: str
    status: str = "Active"


class EnquiryRecord(BaseModel):
    enquiry_id: str
    vendor_id: Optional[str] = None
    customer_name: str
    customer_phone: Optional[str] = None
    group_size: int = 0
    activity_code: Optional[str] = None
    date: Optional[str] = None
    slot_time: Optional[str] = None
    status: str = "New"
    source: str = "AI Front Desk"


class HumanReviewItem(BaseModel):
    review_id: str
    vendor_id: Optional[str] = None
    booking_id: Optional[str] = None
    category: str
    message: str
    status: str = "open"


class VendorProfile(BaseModel):
    vendor_id: str
    name: str
    cities: List[str]
    status: str
    gst_doc_uploaded: bool
    pan_doc_uploaded: bool
    primary_color: str
    secondary_color: str


class CopilotResponse(BaseModel):
    transcript: str
    intent: VendorIntent
    status: str
    reply_hinglish: str
    data: Optional[dict] = None
    demo_transcript: bool = False


class EscalationItem(BaseModel):
    escalation_id: str
    vendor_id: str
    booking_id: Optional[str] = None
    reason: str
    status: str = "open"