"use client";
import { useState } from "react";
import { apiForm } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function NewVendor() {
  const [name, setName] = useState("");
  const [cities, setCities] = useState("");
  const [msg, setMsg] = useState("");
  const router = useRouter();
  async function submit(e: any) {
    e.preventDefault();
    const f = new FormData();
    f.append("name", name);
    f.append("cities", cities);
    const r = await apiForm("/api/vendors/onboard", f);
    setMsg(JSON.stringify(r));
  }
  return (
    <div className="space-y-4 max-w-md">
      <h1 className="text-2xl font-bold text-raft">List a new vendor</h1>
      <form onSubmit={submit} className="bg-white rounded-2xl border p-4 space-y-3">
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Business name" className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
        <input value={cities} onChange={(e) => setCities(e.target.value)} placeholder="City" className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
        <div className="text-xs text-gray-500">GST certificate (upload PDF or photo)</div>
        <div className="text-xs text-gray-500">PAN card (upload PDF or photo)</div>
        <div className="flex gap-2">
          <button type="submit" className="min-h-[44px] px-4 rounded-full bg-raft text-white font-bold">Submit for approval</button>
          <button type="button" onClick={() => router.back()} className="min-h-[44px] px-4 rounded-full border">Cancel</button>
        </div>
        {msg && <div className="text-xs text-gray-500">{msg}</div>}
      </form>
    </div>
  );
}