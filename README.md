# OkGhumo Co-Pilot

FastAPI + SQLite backend with a single-file HTML dashboard (static/index.html).

## Run

```bash
./start.sh
```

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File start.ps1
```

Backend: http://localhost:8000  Frontend: http://localhost:3000

Demo login: `vendor` / `vendor123` or `admin` / `admin123`.

## 60-second demo

1. Sign in as `vendor`.
2. Type: "kal 10 baje 4 log 16km rafting add kar do".
3. Review the draft: activity, date, slot, guests, GST, total, balance.
4. Click **Confirm booking**. The seat grid fills and the ledger updates.
5. Open a second window as `admin` and verify the booking appears without refresh.
6. As admin, run "Approve OKG-..." to verify payment and release nothing; rejected payments release seats.
7. Try "send video OKG-..." on a pending booking to see it blocked.

## Tests

```bash
python -m app.eval
python -m pytest tests/
```

Prices and GST rates are unverified sample values. Set `OPENAI_API_KEY` for live Whisper; otherwise set `DEMO_MODE=true` for the offline stub transcript.

## AI features

- Multi-provider LLM chain: OpenAI -> Gemini -> NVIDIA -> Ollama (fallback). Set keys in `.env` (see `.env.example`); Ollama runs locally with `llama3.2`.
- AI Copilot page (`/ai`): chat + voice, agent actions across bookings/payments/reviews/settlements.
- Knowledge Base (`/rag`): ingest documents and ask questions with RAG (Ollama `nomic-embed-text` embeddings).
- Real-time updates via SSE keep all pages in sync.

Run Ollama locally: `ollama serve` (models `llama3.2` and `nomic-embed-text` should be pulled).