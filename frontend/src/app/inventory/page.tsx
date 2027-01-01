"use client";
import { useEffect, useState } from "react";
import { api, money } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function Inventory() {
  const [activities, setActivities] = useState<any[]>([]);
  const router = useRouter();
  useEffect(() => {
    (async () => {
      try {
        const me = await api("/api/auth/me");
        const a = await api("/api/activities?vendor_id=" + (me.user.vendor_id || ""));
        setActivities(a.activities || []);
      } catch { router.push("/login"); }
    })();
  }, []);
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-bold text-raft">Inventory</h1>
      <div className="grid md:grid-cols-2 gap-3">
        {activities.map((a) => (
          <div key={a.activity_code} className="bg-white rounded-2xl border p-4">
            <div className="font-semibold">{a.name}</div>
            <div className="text-xs text-gray-500 mt-1">Next slot 10:00, pickup at {a.pickup_location}</div>
            <div className="text-xs text-gray-500">{money(a.discounted_paise)} per guest</div>
            <div className="text-raft font-bold mt-1">{a.max_slot_pax} seats free</div>
          </div>
        ))}
        {activities.length === 0 && <div className="text-sm text-gray-500">No activities.</div>}
      </div>
    </div>
  );
}