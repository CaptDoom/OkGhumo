"use client";
import { useEffect, useState } from "react";
import { api, money } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function Settlements() {
  const [data, setData] = useState<any>(null);
  const [bookings, setBookings] = useState<any[]>([]);
  const router = useRouter();
  useEffect(() => {
    (async () => {
      try {
        const me = await api("/api/auth/me");
        const vid = me.user.vendor_id || "";
        const s = await api("/api/settlements?vendor_id=" + vid);
        setData(s);
        const b = await api("/api/bookings?vendor_id=" + vid);
        setBookings(b.bookings || []);
      } catch { router.push("/login"); }
    })();
  }, []);
  if (!data) return <div className="text-sm">Loading...</div>;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Settlements</h1>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Gross sales</div><div className="text-lg font-bold">{money(data.gross_sales_paise)}</div></div>
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">GST</div><div className="text-lg font-bold">{money(data.gst_paise)}</div></div>
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Agent commission</div><div className="text-lg font-bold">{money(data.agent_commission_paise)}</div></div>
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Vendor net</div><div className="text-lg font-bold">{money(data.net_vendor_payout_paise)}</div></div>
      </div>
      <div className="bg-white rounded-2xl border p-4 overflow-x-auto">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-gray-500 border-b"><th className="py-2">Booking</th><th>Activity</th><th>Agent</th><th>Gross</th><th>Commission</th><th>Payment</th></tr></thead>
          <tbody>
            {bookings.map((b) => (
              <tr key={b.booking_id} className="border-b last:border-0">
                <td className="py-2">{b.booking_id}</td>
                <td>{b.activity_code}</td>
                <td>{b.agent_name}</td>
                <td>{money(b.gross_amount_paise)}</td>
                <td>{money(b.agent_commission_paise)}</td>
                <td>{b.payment_status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}