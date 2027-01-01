# Decisions

- Passwords hashed with bcrypt (argon2 not required).
- Timezone Asia/Kolkata used for `_now()` and `resolve_date()`.
- Activity detection now scores vendor activities first, falls back to legacy hardcoded map for backward compatibility.
- Conversation state is kept in process memory keyed by vendor_id to support multi-turn slot filling.
- Admin approve/reject/cancel actions require a spoken/text "confirm" before mutation.
- Video send returns "queued (not sent)" unless VIDEO_API_KEY/TWILIO/SENDGRID credentials are present.
- Demo mode transcription returns a canned transcript only when DEMO_MODE=true and labels it via demo_transcript.
- RAG documents are scoped by vendor_id; admin sees all.
- Settlements and overview revenue exclude rejected/cancelled bookings.
- IDs use max(suffix)+1 instead of COUNT(*) to avoid collisions after deletes.
- Unauthenticated /copilot/* and /okghumo/* routes removed.
- UI remains single HTML file; README updated accordingly.
- DB regenerated on schema changes; existing okghumo.db may be stale.