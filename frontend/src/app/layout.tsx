import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";
import FloatingAssistant from "@/components/FloatingAssistant";

export const metadata: Metadata = { title: "OkGhumo" };

const NAV = [
  { href: "/landing", label: "Landing" },
  { href: "/", label: "Front desk" },
  { href: "/overview", label: "Overview" },
  { href: "/bookings", label: "Bookings" },
  { href: "/inventory", label: "Inventory" },
  { href: "/slot-calendar", label: "Slot calendar" },
  { href: "/settlements", label: "Settlements" },
  { href: "/customers", label: "Customers" },
  { href: "/enquiries", label: "Enquiries" },
  { href: "/human-review", label: "Human review" },
  { href: "/knowledge-base", label: "Knowledge base" },
  { href: "/vendors/new", label: "New vendor" },
  { href: "/design-system", label: "Design system" },
  { href: "/settings", label: "Settings" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-blush text-ink">
        <div className="flex min-h-screen">
          <aside className="hidden md:flex fixed left-0 top-0 h-full w-64 bg-white border-r flex-col z-40">
            <div className="p-5 border-b">
              <h1 className="text-xl font-bold text-raft">OkGhumo</h1>
              <p className="text-xs opacity-80">Operator co-pilot</p>
            </div>
            <nav className="flex-1 overflow-y-auto p-3 space-y-1">
              {NAV.map((n) => (
                <Link key={n.href} href={n.href} className="block rounded-xl px-3 py-2 text-sm hover:bg-blush">
                  {n.label}
                </Link>
              ))}
            </nav>
          </aside>
          <main className="flex-1 md:ml-64 pb-20 md:pb-0">
            <div className="max-w-6xl mx-auto p-4 md:p-6">{children}</div>
            <FloatingAssistant />
          </main>
        </div>
        <nav className="md:hidden fixed bottom-0 left-0 right-0 bg-white border-t flex overflow-x-auto z-40">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} className="flex-1 text-center text-xs py-2 px-1">
              {n.label}
            </Link>
          ))}
        </nav>
      </body>
    </html>
  );
}