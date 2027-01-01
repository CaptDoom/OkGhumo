"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { usePathname } from "next/navigation";

export default function FloatingAssistant() {
  const pathname = usePathname();
  if (pathname === "/") return null;
  const [open, setOpen] = useState(false);
  const [msg, setMsg] = useState("");
  const [reply, setReply] = useState("");
  const [loading, setLoading] = useState(false);
  async function send() {
    if (!msg.trim()) return;
    setLoading(true);
    try {
      const r = await api("/api/ai/chat", { method: "POST", body: JSON.stringify({ message: msg }) });
      setReply(r.reply || JSON.stringify(r));
    } catch (e: any) { setReply("Error: " + e.message); }
    setLoading(false);
  }
  return (
    <>
      <button onClick={() => setOpen(!open)} className="fixed bottom-20 md:bottom-6 right-6 z-50 w-12 h-12 rounded-full bg-raft text-white shadow-lg">AI</button>
      {open && (
        <div className="fixed bottom-36 md:bottom-24 right-6 z-50 w-80 bg-white border rounded-2xl shadow-xl p-3 space-y-2">
          <div className="text-sm font-bold text-raft">Assistant</div>
          <input value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="Ask..." className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
          <button onClick={send} disabled={loading} className="w-full min-h-[44px] rounded-full bg-raft text-white font-bold">{loading ? "..." : "Send"}</button>
          {reply && <div className="text-xs bg-blush p-2 rounded whitespace-pre-wrap">{reply}</div>}
        </div>
      )}
    </>
  );
}