"use client";
import { useEffect, useState } from "react";
import { api, money } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function HumanReview() {
  const [items, setItems] = useState<any[]>([]);
  const [bookings, setBookings] = useState<any[]>([]);
  const router = useRouter();
  async function load() {
    const me = await api("/api/auth/me");
    const vid = me.user.role === "admin" ? "" : me.user.vendor_id || "";
    const r = await api("/api/human-review?vendor_id=" + vid);
    setItems(r.items || []);
    const b = await api("/api/bookings?vendor_id=" + vid);
    setBookings(b.bookings || []);
  }
  useEffect(() => { load().catch(() => router.push("/login")); }, []);
  async function approve(id: string) {
    const f = new FormData(); f.append("action", "approve");
    await (await fetch((process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000") + "/api/bookings/" + id + "/verify-payment", { method: "POST", body: f, credentials: "include" })).json();
    await load();
  }
  async function reject(id: string) {
    const f = new FormData(); f.append("action", "reject");
    await (await fetch((process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000") + "/api/bookings/" + id + "/verify-payment", { method: "POST", body: f, credentials: "include" })).json();
    await load();
  }
  async function resolve(id: string) {
    await api("/api/human-review/" + id + "/resolve", { method: "POST" });
    await load();
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Human review</h1>
      {items.map((r) => {
        const b = bookings.find((x) => x.booking_id === r.booking_id);
        return (
          <div key={r.review_id} className="bg-white rounded-2xl border p-4">
            <div className="font-semibold">{r.review_id} — {r.category} ({r.status})</div>
            {r.booking_id && <div className="text-xs text-gray-500">{r.booking_id} — {b ? b.activity_code : ""} {b ? b.pax_count + " pax" : ""} {b ? money(b.gross_amount_paise) : ""}</div>}
            {r.category === "payment_proof" && r.status === "open" && (
              <div className="flex gap-2 mt-3">
                <button onClick={() => approve(r.booking_id)} className="flex-1 min-h-[44px] rounded-full bg-raft text-white font-bold">Approve payment</button>
                <button onClick={() => reject(r.booking_id)} className="flex-1 min-h-[44px] rounded-full border">Reject</button>
              </div>
            )}
            {r.category === "medical_edge_case" && <div className="text-xs support mt-2">Medical question. Ops calls back.</div>}
            {r.status === "open" && r.category !== "payment_proof" && (
              <button onClick={() => resolve(r.review_id)} className="mt-2 text-xs bg-green-600 text-white rounded px-2 py-1">Resolve</button>
            )}
          </div>
        );
      })}
      {items.length === 0 && <div className="text-sm text-gray-500">No reviews.</div>}
    </div>
  );
}