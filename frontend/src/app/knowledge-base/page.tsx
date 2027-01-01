"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function KnowledgeBase() {
  const [docs, setDocs] = useState<any[]>([]);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<any>(null);
  const [err, setErr] = useState("");
  const router = useRouter();
  async function load() {
    const r = await api("/api/rag/documents");
    setDocs(r.documents || []);
  }
  useEffect(() => { load().catch(() => router.push("/login")); }, []);
  async function ingest() {
    setErr("");
    try { await api("/api/rag/ingest", { method: "POST", body: JSON.stringify({ title, content }) }); setTitle(""); setContent(""); await load(); }
    catch (e: any) { setErr(e.message); }
  }
  async function search() {
    setErr("");
    try { setResult(await api("/api/rag/query", { method: "POST", body: JSON.stringify({ query, top_k: 5 }) })); }
    catch (e: any) { setErr(e.message); }
  }
  async function del(id: string) {
    await api("/api/rag/documents/" + id, { method: "DELETE" });
    await load();
  }
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Knowledge base</h1>
      {err && <div className="text-sm text-raft">{err}</div>}
      <div className="bg-white rounded-2xl border p-4 space-y-2">
        <h2 className="font-semibold">Ingest document</h2>
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" className="w-full border rounded-xl px-3 py-2 min-h-[44px]" />
        <textarea value={content} onChange={(e) => setContent(e.target.value)} placeholder="Paste text..." rows={5} className="w-full border rounded-xl px-3 py-2" />
        <button onClick={ingest} className="min-h-[44px] px-4 rounded-full bg-raft text-white font-bold">Ingest</button>
      </div>
      <div className="bg-white rounded-2xl border p-4 space-y-2">
        <h2 className="font-semibold">Query</h2>
        <div className="flex gap-2">
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Ask..." className="flex-1 border rounded-xl px-3 py-2 min-h-[44px]" />
          <button onClick={search} className="min-h-[44px] px-4 rounded-full bg-raft text-white font-bold">Search</button>
        </div>
        {result && (
          <div className="mt-2">
            <div className="bg-blush rounded-xl p-3 text-sm whitespace-pre-wrap">{result.answer}</div>
            <div className="text-xs text-gray-500 mt-1">Provider: {result.provider}</div>
            <details className="text-xs mt-1"><summary className="cursor-pointer">Sources ({result.hits?.length || 0})</summary>
              <ul className="mt-2 space-y-1">{(result.hits || []).map((h: any) => <li key={h.chunk_id} className="bg-gray-100 p-2 rounded">{h.title}: {h.content?.slice(0,120)}...</li>)}</ul>
            </details>
          </div>
        )}
      </div>
      <div className="bg-white rounded-2xl border p-4">
        <h2 className="font-semibold mb-2">Documents ({docs.length})</h2>
        <ul className="space-y-2">
          {docs.map((d) => (
            <li key={d.doc_id} className="flex items-center justify-between border rounded-xl px-3 py-2">
              <span className="text-sm">{d.title} <span className="text-xs text-gray-500">({d.doc_id})</span></span>
              <button onClick={() => del(d.doc_id)} className="text-xs text-raft">Delete</button>
            </li>
          ))}
          {docs.length === 0 && <li className="text-sm text-gray-500">No documents.</li>}
        </ul>
      </div>
    </div>
  );
}