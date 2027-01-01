"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function LoginPage() {
  const [u, setU] = useState("");
  const [p, setP] = useState("");
  const [err, setErr] = useState("");
  const router = useRouter();
  async function submit() {
    try {
      await api("/api/auth/login", { method: "POST", body: JSON.stringify({ username: u, password: p }) });
      router.push("/");
    } catch (e: any) {
      setErr(e.message);
    }
  }
  return (
    <div className="max-w-sm mx-auto mt-20 bg-white rounded-2xl border p-6 shadow-sm">
      <h2 className="text-lg font-bold mb-4 text-raft">Sign in</h2>
      <input className="w-full border rounded-xl px-3 py-2 mb-2 min-h-[44px]" placeholder="Username" value={u} onChange={(e) => setU(e.target.value)} />
      <input className="w-full border rounded-xl px-3 py-2 mb-3 min-h-[44px]" type="password" placeholder="Password" value={p} onChange={(e) => setP(e.target.value)} />
      <button onClick={submit} className="w-full min-h-[44px] rounded-full bg-raft text-white font-bold">Login</button>
      {err && <div className="text-sm text-raft mt-2">{err}</div>}
    </div>
  );
}