import os
import json
import uuid
import math
import sqlite3
from typing import List, Dict, Any, Optional

from .llm import embed_text

_DB = os.getenv("OKGHUMO_DB_PATH", "okghumo.db")


def _conn():
    c = sqlite3.connect(_DB)
    c.row_factory = sqlite3.Row
    return c


def init_rag_tables():
    c = _conn()
    c.execute("""CREATE TABLE IF NOT EXISTS rag_documents (
        doc_id TEXT PRIMARY KEY,
        title TEXT,
        source TEXT,
        vendor_id TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS rag_chunks (
        chunk_id TEXT PRIMARY KEY,
        doc_id TEXT,
        content TEXT,
        embedding TEXT,
        FOREIGN KEY(doc_id) REFERENCES rag_documents(doc_id)
    )""")
    # migration: add vendor_id column if missing
    try:
        c.execute("ALTER TABLE rag_documents ADD COLUMN vendor_id TEXT")
    except Exception:
        pass
    c.commit()
    c.close()


def _chunk(text: str, size: int = 800, overlap: int = 120) -> List[str]:
    chunks = []
    i = 0
    n = len(text)
    while i < n:
        chunks.append(text[i:i+size])
        i += size - overlap
        if i >= n:
            break
    return [c.strip() for c in chunks if c.strip()]


def ingest_document(title: str, content: str, source: str = "upload", vendor_id: str = None) -> Dict[str, Any]:
    init_rag_tables()
    doc_id = "DOC-" + uuid.uuid4().hex[:8].upper()
    c = _conn()
    c.execute("INSERT INTO rag_documents (doc_id, title, source, vendor_id) VALUES (?,?,?,?)", (doc_id, title, source, vendor_id))
    chunks = _chunk(content)
    for ch in chunks:
        emb = embed_text(ch)
        cid = "CH-" + uuid.uuid4().hex[:10].upper()
        c.execute("INSERT INTO rag_chunks (chunk_id, doc_id, content, embedding) VALUES (?,?,?,?)",
                  (cid, doc_id, ch, json.dumps(emb)))
    c.commit()
    c.close()
    return {"doc_id": doc_id, "title": title, "chunks": len(chunks)}


def _cosine(a, b):
    if not a or not b or len(a) != len(b):
        # pad
        n = max(len(a), len(b))
        a = a + [0.0]*(n-len(a))
        b = b + [0.0]*(n-len(b))
    dot = sum(x*y for x, y in zip(a, b))
    na = math.sqrt(sum(x*x for x in a))
    nb = math.sqrt(sum(x*x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def retrieve(query: str, top_k: int = 5, vendor_id: str = None) -> List[Dict[str, Any]]:
    init_rag_tables()
    qemb = embed_text(query)
    c = _conn()
    if vendor_id:
        doc_ids = [r["doc_id"] for r in c.execute("SELECT doc_id FROM rag_documents WHERE vendor_id=? OR vendor_id IS NULL", (vendor_id,)).fetchall()]
    else:
        doc_ids = [r["doc_id"] for r in c.execute("SELECT doc_id FROM rag_documents").fetchall()]
    placeholders = ",".join("?" for _ in doc_ids) if doc_ids else "''"
    if doc_ids:
        rows = c.execute(f"SELECT chunk_id, doc_id, content, embedding FROM rag_chunks WHERE doc_id IN ({placeholders})", doc_ids).fetchall()
    else:
        rows = []
    docs = {r["doc_id"]: r for r in c.execute("SELECT doc_id, title, vendor_id FROM rag_documents").fetchall()}
    c.close()
    scored = []
    for r in rows:
        try:
            emb = json.loads(r["embedding"])
        except Exception:
            emb = []
        scored.append((r, _cosine(qemb, emb)))
    scored.sort(key=lambda x: x[1], reverse=True)
    out = []
    for r, sc in scored[:top_k]:
        d = docs.get(r["doc_id"])
        out.append({
            "chunk_id": r["chunk_id"],
            "doc_id": r["doc_id"],
            "title": d["title"] if d else r["doc_id"],
            "content": r["content"],
            "score": round(sc, 4),
        })
    return out


def list_documents(vendor_id: str = None) -> List[Dict[str, Any]]:
    init_rag_tables()
    c = _conn()
    if vendor_id:
        rows = c.execute("SELECT doc_id, title, source, vendor_id, created_at FROM rag_documents WHERE vendor_id=? OR vendor_id IS NULL ORDER BY created_at DESC", (vendor_id,)).fetchall()
    else:
        rows = c.execute("SELECT doc_id, title, source, vendor_id, created_at FROM rag_documents ORDER BY created_at DESC").fetchall()
    c.close()
    return [dict(r) for r in rows]


def delete_document(doc_id: str, vendor_id: str = None) -> bool:
    init_rag_tables()
    c = _conn()
    if vendor_id:
        row = c.execute("SELECT vendor_id FROM rag_documents WHERE doc_id=?", (doc_id,)).fetchone()
        if row and row["vendor_id"] not in (None, vendor_id):
            c.close()
            return False
    c.execute("DELETE FROM rag_chunks WHERE doc_id=?", (doc_id,))
    c.execute("DELETE FROM rag_documents WHERE doc_id=?", (doc_id,))
    c.commit()
    c.close()
    return True
