"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function Customers() {
  const [phone, setPhone] = useState("");
  const [result, setResult] = useState<any>(null);
  const [err, setErr] = useState("");
  const router = useRouter();
  async function lookup() {
    setErr("");
    try {
      const r = await api("/api/customers/" + encodeURIComponent(phone));
      setResult(r);
    } catch (e: any) { setErr(e.message); }
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Customers</h1>
      <div className="bg-white rounded-2xl border p-4">
        <div className="flex gap-2">
          <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="Phone" className="flex-1 border rounded-xl px-3 py-2 min-h-[44px]" />
          <button onClick={lookup} className="min-h-[44px] px-4 rounded-full bg-raft text-white font-bold">Lookup</button>
        </div>
        {err && <div className="text-sm text-raft mt-2">{err}</div>}
        {result && <pre className="mt-3 text-xs bg-blush p-2 rounded overflow-x-auto">{JSON.stringify(result, null, 2)}</pre>}
      </div>
    </div>
  );
}