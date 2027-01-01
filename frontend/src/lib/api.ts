const BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";

export async function api(path: string, opts: RequestInit = {}) {
  const r = await fetch(BASE + path, {
    credentials: "include",
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!r.ok) throw new Error(await r.text() || r.statusText);
  return r.json();
}

export async function apiForm(path: string, form: FormData) {
  const r = await fetch(BASE + path, { method: "POST", body: form, credentials: "include" });
  if (!r.ok) throw new Error(await r.text() || r.statusText);
  return r.json();
}

export function money(p: number) {
  return "₹" + (p / 100).toLocaleString("en-IN");
}