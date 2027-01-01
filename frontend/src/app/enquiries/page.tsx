"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function Enquiries() {
  const [items, setItems] = useState<any[]>([]);
  const [form, setForm] = useState({ customer_name: "", customer_phone: "", group_size: 1, activity_code: "", date: "", slot_time: "" });
  const router = useRouter();
  async function load() {
    const me = await api("/api/auth/me");
    const vid = me.user.role === "admin" ? "" : me.user.vendor_id || "";
    const r = await api("/api/enquiries?vendor_id=" + vid);
    setItems(r.items || []);
  }
  useEffect(() => { load().catch(() => router.push("/login")); }, []);
  async function create() {
    const me = await api("/api/auth/me");
    await api("/api/enquiries", { method: "POST", body: JSON.stringify({ ...form, vendor_id: me.user.vendor_id }) });
    await load();
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Enquiries</h1>
      <div className="bg-white rounded-2xl border p-4 space-y-2">
        <input placeholder="Name" value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
        <input placeholder="Phone" value={form.customer_phone} onChange={(e) => setForm({ ...form, customer_phone: e.target.value })} className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
        <input placeholder="Group size" type="number" value={form.group_size} onChange={(e) => setForm({ ...form, group_size: Number(e.target.value) })} className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
        <button onClick={create} className="min-h-[44px] px-4 rounded-full bg-raft text-white font-bold">Create enquiry</button>
      </div>
      <div className="bg-white rounded-2xl border p-4">
        <ul className="space-y-2">
          {items.map((e) => (
            <li key={e.enquiry_id} className="border rounded-xl p-3 text-sm">
              <div className="font-semibold">{e.enquiry_id} — {e.customer_name} ({e.status})</div>
              <div className="text-xs text-gray-500">{e.customer_phone} · {e.group_size} pax</div>
            </li>
          ))}
          {items.length === 0 && <li className="text-sm text-gray-500">No enquiries.</li>}
        </ul>
      </div>
    </div>
  );
}