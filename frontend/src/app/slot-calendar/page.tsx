"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function SlotCalendar() {
  const [activities, setActivities] = useState<any[]>([]);
  const [date, setDate] = useState("");
  useEffect(() => { setDate(new Date().toISOString().slice(0, 10)); }, []);
  const router = useRouter();
  useEffect(() => {
    (async () => {
      try {
        const me = await api("/api/auth/me");
        const vid = me.user.role === "admin" ? "" : me.user.vendor_id || "";
        const a = await api("/api/activities?vendor_id=" + vid);
        setActivities(a.activities || []);
      } catch { router.push("/login"); }
    })();
  }, []);
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Slot calendar</h1>
      <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="border rounded-xl px-3 py-2 min-h-[44px]" />
      <div className="space-y-3">
        {activities.map((a) => (
          <div key={a.activity_code} className="bg-white rounded-2xl border p-4">
            <div className="font-semibold">{a.name}</div>
            <div className="flex flex-wrap gap-2 mt-2">
              {(a.slots || []).map((s: string) => (
                <span key={s} className="px-2 py-1 rounded-lg border text-xs">{s} · {a.max_slot_pax} cap</span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}