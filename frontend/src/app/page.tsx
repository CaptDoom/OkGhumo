"use client";
import { useEffect, useState } from "react";
import { api, money } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function FrontDesk() {
  const [user, setUser] = useState<any>(null);
  const [activities, setActivities] = useState<any[]>([]);
  const [bookings, setBookings] = useState<any[]>([]);
  const [text, setText] = useState("Kal 10 baje 4 log 16km rafting add kar do");
  const [draft, setDraft] = useState<any>(null);
  const [reply, setReply] = useState("");
  const [error, setError] = useState("");
  const router = useRouter();

  useEffect(() => {
    (async () => {
      try {
        const me = await api("/api/auth/me");
        setUser(me.user);
        await load(me.user.vendor_id);
      } catch {
        router.push("/login");
      }
    })();
  }, []);

  async function load(vid?: string) {
    const v = vid || "";
    const [a, b] = await Promise.all([
      api("/api/activities?vendor_id=" + v),
      api("/api/bookings?vendor_id=" + v),
    ]);
    setActivities(a.activities || []);
    setBookings(b.bookings || []);
  }

  async function check() {
    setError("");
    try {
      const d = await api("/api/copilot/text", { method: "POST", body: JSON.stringify({ message: text, vendor_id: user?.vendor_id }) });
      setDraft(d.data || null);
      setReply(d.reply_hinglish || "");
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function confirm() {
    if (!draft) return;
    try {
      const d = await api("/api/bookings/confirm", { method: "POST", body: JSON.stringify({ draft: { ...draft, vendor_id: user?.vendor_id }, idempotency_key: "idem-" + Date.now() }) });
      setReply("Saved " + d.booking.booking_id + ". Payment proof pending.");
      setDraft(null);
      await load(user?.vendor_id);
    } catch (e: any) {
      setError(e.message);
    }
  }

  const act = activities.find((a) => a.activity_code === "RAFT_16KM") || activities[0];
  const date = draft?.date || "";
  const slot = draft?.slot_time || "";
  const booked = act ? bookings.filter((b) => b.activity_code === act.activity_code && b.date === date && b.slot_time === slot && b.payment_status !== "rejected").reduce((n: number, b: any) => n + b.pax_count, 0) : 0;
  const free = act ? act.max_slot_pax - booked : 0;

  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl border p-5 shadow-sm">
        <h2 className="text-lg font-bold mb-1 text-raft">Namaste. Boliye, kya karna hai?</h2>
        <p className="text-xs support mb-3">Booking, slots ya hisaab</p>
        {error && <div className="text-sm text-raft bg-blush border border-raft rounded-lg px-3 py-2 mb-2">{error}</div>}
        <div className="flex gap-2">
          <input value={text} onChange={(e) => setText(e.target.value)} className="flex-1 min-h-[44px] border rounded-xl px-3 text-sm" />
          <button onClick={check} className="min-h-[44px] px-5 rounded-full bg-raft text-white text-sm font-bold">Check before saving</button>
        </div>
        {draft && <p className="mt-2 text-sm text-gray-500">{draft.activity_code}, {date}, {slot} — Draft (Pending Confirmation)</p>}
        {!draft && reply && <p className="mt-2 text-sm text-raft">{reply}</p>}
      </div>

      <div className="bg-white rounded-2xl border p-5 shadow-sm">
        <div className="flex items-baseline justify-between mb-1">
          <h3 className="font-bold">{act ? act.activity_code + " " + act.name : "Activity"}, {date || "—"}, {slot || "—"}</h3>
        </div>
        <div className="text-raft font-bold text-xl mb-3">{free} of {act?.max_slot_pax ?? 0} seats free</div>
        <div className="grid grid-cols-8 gap-2 mb-2 max-w-[280px]">
          {Array.from({ length: act?.max_slot_pax ?? 0 }, (_, i) => (
            <span key={i} className={`w-4 h-4 rounded-full border-2 ${i < booked ? "bg-raft border-raft" : "bg-pink-100 border-pink-200"}`} />
          ))}
        </div>
        <p className="text-xs text-gray-500 mb-4">Red dots are booked.</p>
        <div className="text-xs text-gray-500 mb-2">Pickup: {act?.pickup_location} · Start: {act?.spot_location} · {money(act?.discounted_paise ?? 0)} per guest</div>
        {draft && (
          <div className="border rounded-xl p-4 space-y-2 text-sm">
            <div className="font-semibold mb-2">Booking Draft Summary</div>
            <div className="flex justify-between"><span className="text-gray-500">Activity</span><b>{draft.activity_code}</b></div>
            <div className="flex justify-between"><span className="text-gray-500">Date & Slot</span><b>{date}, {slot}</b></div>
            <div className="flex justify-between"><span className="text-gray-500">Guests</span><b>{draft.pax_count} pax</b></div>
            <div className="flex justify-between"><span className="text-gray-500">GST</span><b>{money(draft.gst_paise || 0)}</b></div>
            <div className="flex justify-between"><span className="text-gray-500">Total</span><b>{money(draft.gross_amount_paise || 0)}</b></div>
            <div className="flex gap-2 mt-3">
              <button onClick={confirm} className="flex-1 min-h-[44px] rounded-full bg-raft text-white font-bold">Confirm booking</button>
              <button onClick={() => setDraft(null)} className="flex-1 min-h-[44px] rounded-full border">Cancel</button>
            </div>
          </div>
        )}
      </div>
      <p className="text-xs support text-center">Tap to speak. Nothing is saved until you confirm.</p>
    </div>
  );
}