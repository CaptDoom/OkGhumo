"use client";
import { useEffect, useState } from "react";
import { api, money } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function Overview() {
  const [data, setData] = useState<any>(null);
  const router = useRouter();
  useEffect(() => {
    (async () => {
      try {
        const me = await api("/api/auth/me");
        if (me.user.role !== "admin") { router.push("/"); return; }
        const o = await api("/api/overview");
        setData(o);
      } catch { router.push("/login"); }
    })();
  }, []);
  if (!data) return <div className="text-sm">Loading...</div>;
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Today across vendors</h1>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Bookings</div><div className="text-2xl font-bold">{data.total_bookings}</div></div>
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Revenue</div><div className="text-2xl font-bold">{money(data.total_revenue_paise)}</div></div>
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Active vendors</div><div className="text-2xl font-bold">{data.active_vendors}</div></div>
        <div className="bg-white rounded-2xl border p-4"><div className="text-xs text-gray-500">Proofs pending</div><div className="text-2xl font-bold">{data.pending_proof_count}</div></div>
      </div>
      <div className="bg-white rounded-2xl border p-4">
        <h2 className="font-semibold mb-2">Vendors</h2>
        <table className="w-full text-sm">
          <thead><tr className="text-left text-gray-500 border-b"><th className="py-2">Vendor</th><th>City</th><th>Status</th><th>Bookings</th><th></th></tr></thead>
          <tbody>
            {(data.vendors || []).map((v: any) => (
              <tr key={v.vendor_id} className="border-b last:border-0">
                <td className="py-2">{v.name}</td>
                <td>{(v.cities || []).join(", ")}</td>
                <td>{v.status}</td>
                <td>{v.bookings_count}</td>
                <td>{v.status === "Pending" && <button className="text-xs bg-raft text-white rounded px-2 py-1">Approve</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-3"><a href="/vendors/new" className="text-sm text-raft font-bold">List a new vendor</a></div>
      </div>
    </div>
  );
}