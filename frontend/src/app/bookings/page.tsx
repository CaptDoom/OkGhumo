"use client";
import { useEffect, useState } from "react";
import { api, money } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function Bookings() {
  const [bookings, setBookings] = useState<any[]>([]);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const router = useRouter();
  async function load() {
    const me = await api("/api/auth/me");
    const vid = me.user.role === "admin" ? "" : me.user.vendor_id || "";
    const r = await api("/api/bookings?vendor_id=" + vid);
    setBookings(r.bookings || []);
  }
  useEffect(() => { load().catch(() => router.push("/login")); }, []);
  const filtered = bookings.filter((b) =>
    (!q || b.booking_id.includes(q) || (b.customer_name || "").toLowerCase().includes(q.toLowerCase())) &&
    (!status || b.payment_status === status)
  );
  async function cancel(id: string) {
    // mark needs review as cancel request
    await api("/api/bookings/" + id, { method: "PATCH" }).catch(() => {});
    await load();
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Bookings</h1>
      <div className="flex gap-2">
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" className="flex-1 border rounded-xl px-3 py-2 min-h-[44px]" />
        <select value={status} onChange={(e) => setStatus(e.target.value)} className="border rounded-xl px-3 py-2 min-h-[44px]">
          <option value="">All</option>
          <option value="pending_proof">Pending proof</option>
          <option value="paid_upi">Paid UPI</option>
          <option value="paid_cash">Paid cash</option>
          <option value="rejected">Rejected</option>
        </select>
      </div>
      <div className="bg-white rounded-2xl border p-4 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-gray-500 border-b"><th className="py-2">ID</th><th>Activity</th><th>Date/Slot</th><th>Pax</th><th>Total</th><th>Status</th></tr></thead>
          <tbody>
            {filtered.map((b) => (
              <tr key={b.booking_id} className="border-b last:border-0">
                <td className="py-2">{b.booking_id}</td>
                <td>{b.activity_code}</td>
                <td>{b.date} {b.slot_time}</td>
                <td>{b.pax_count}</td>
                <td>{money(b.gross_amount_paise)}</td>
                <td>{b.payment_status}</td>
              </tr>
            ))}
            {filtered.length === 0 && <tr><td colSpan={6} className="py-4 text-center text-gray-500">No bookings.</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  );
}