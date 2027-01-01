"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useRouter } from "next/navigation";

const PROVIDERS = ["ollama", "openai", "gemini", "nvidia"];

export default function Settings() {
  const [provider, setProvider] = useState("ollama");
  const [model, setModel] = useState("");
  const [status, setStatus] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const router = useRouter();
  useEffect(() => {
    (async () => {
      try {
        await api("/api/auth/me");
        const s = await api("/api/settings");
        setProvider(s.provider || "ollama");
        setModel(s.model_id || "");
      } catch { router.push("/login"); }
    })();
  }, []);
  async function save() {
    const f = new FormData();
    f.append("provider", provider);
    f.append("model_id", model);
    const r = await (await fetch((process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000") + "/api/settings/test-provider", { method: "POST", body: f, credentials: "include" })).json();
    setMsg(JSON.stringify(r));
    const st = await api("/api/ai/status");
    setStatus(st);
  }
  async function check() {
    const st = await api("/api/ai/status");
    setStatus(st);
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Settings</h1>
      <div className="bg-white rounded-2xl border p-4 space-y-3">
        <div>
          <label className="text-xs text-gray-500">Provider</label>
          <select value={provider} onChange={(e) => setProvider(e.target.value)} className="w-full border rounded-xl px-3 py-2 min-h-[44px]">
            {PROVIDERS.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
        </div>
        <div>
          <label className="text-xs text-gray-500">Model ID</label>
          <input value={model} onChange={(e) => setModel(e.target.value)} className="w-full border rounded-xl px-3 py-2 min-h-[44px]" placeholder="llama3.2:latest" />
        </div>
        <div className="flex gap-2">
          <button onClick={save} className="min-h-[44px] px-4 rounded-full bg-raft text-white font-bold">Save & test</button>
          <button onClick={check} className="min-h-[44px] px-4 rounded-full border">Health check</button>
        </div>
        {msg && <div className="text-xs text-gray-500">{msg}</div>}
        {status && <pre className="text-xs bg-blush p-2 rounded">{JSON.stringify(status, null, 2)}</pre>}
      </div>
    </div>
  );
}