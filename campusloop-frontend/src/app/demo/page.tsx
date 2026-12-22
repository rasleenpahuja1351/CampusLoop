"use client";

// Demo tools for judges and presenters. Not linked anywhere on the site: open /demo/ directly.
import Link from "next/link";
import { useState } from "react";
import { BarChart3, ChevronRight, Clock, Sparkles, UserPlus } from "lucide-react";
import { Avatar, Body, Header, Screen, useToast } from "@/components/ui";
import { API_URL, GOLDEN_USERS, clock, getUser, post, setUser } from "@/lib/api";
import { useApi, useUserId } from "@/lib/hooks";
import { useSWRConfig } from "swr";

export default function DemoPage() {
  const toast = useToast();
  const uid = useUserId();
  const { data: clk, mutate: mutateClock } = useApi<{ now: string; next_events: { label: string; at: string }[] }>("/admin/clock");
  const { data: sw } = useApi<{ connected: boolean; mode: string }>("/auth/swiggy/status");
  const { mutate } = useSWRConfig();
  const [busy, setBusy] = useState<string | null>(null);
  const [guestName, setGuestName] = useState("");

  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    try {
      await fn();
      toast.show(ok);
      await mutateClock();
      mutate(() => true);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };

  const bots = async () => {
    const res = await fetch(`${API_URL}/api/v1/windows`, { headers: { "X-Demo-User": getUser() } }).then((r) => r.json());
    const w = res.windows?.find((x: { deal?: unknown }) => x.deal) ?? res.windows?.[0];
    if (!w) throw new Error("No open window. Jump to 9 PM first.");
    return post(`/admin/demo/bots?window_id=${w.id}&n=5`);
  };

  const connectSwiggy = async () => {
    const r = await post<{ url?: string; authorize_url?: string }>(`/auth/swiggy/start?redirect_after=${encodeURIComponent("/account/")}`);
    const url = r.url || r.authorize_url;
    if (url) window.location.href = url;
    else toast.show("Swiggy login is not available on this server yet");
  };

  return (
    <Screen>
      {toast.node}
      <Header title="Demo tools" sub="Switch students, move the clock, see the models" back="/" />
      <Body>
        <div className="card flex flex-col gap-3">
          <div className="text-base font-extrabold">Act as a student</div>
          <div className="m">Demo mode: switch between the four friends to show Party Split on one phone, or open the app on several phones.</div>
          <div className="flex gap-2">
            {GOLDEN_USERS.map((u, i) => (
              <button
                key={u}
                onClick={() => setUser(u)}
                className={`flex flex-1 flex-col items-center gap-1 rounded-2xl p-2.5 text-xs font-bold capitalize ${uid === u ? "border-[1.5px] border-o bg-otint text-o2" : "bg-soft text-mu"}`}
              >
                <Avatar name={u} i={i} size={36} />
                {u}
              </button>
            ))}
          </div>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              run("guest", async () => {
                const r = await post<{ user: { id: string } }>("/auth/guest", { name: guestName || "Guest" });
                setUser(r.user.id);
              }, "Signed in as a new guest");
            }}
          >
            <input
              value={guestName}
              onChange={(e) => setGuestName(e.target.value)}
              placeholder="Judge? Join as a guest"
              className="min-w-0 flex-1 rounded-xl border border-line px-3 py-2 text-sm outline-none focus:border-o"
            />
            <button className="btn-o flex items-center gap-1 rounded-xl px-3 text-sm font-extrabold" disabled={busy === "guest"}>
              <UserPlus size={16} />
              Join
            </button>
          </form>
        </div>

        <div className="card flex flex-col gap-2.5">
          <div className="flex items-center gap-2 text-base font-extrabold">
            <Clock size={18} className="text-o2" />
            Demo clock
          </div>
          <div className="m">Server time: {clk ? clock(clk.now) : "…"}. The evening timeline runs on this clock.</div>
          <div className="grid grid-cols-2 gap-2">
            <DemoBtn busy={busy === "eve"} onClick={() => run("eve", () => post("/admin/demo/evening"), "It's 9 PM: deals live, windows open")}>
              Jump to 9 PM (one tap demo)
            </DemoBtn>
            <DemoBtn busy={busy === "adv"} onClick={() => run("adv", () => post("/admin/clock", { advance_minutes: 15 }), "Moved 15 minutes ahead")}>
              +15 minutes
            </DemoBtn>
            <DemoBtn busy={busy === "bots"} onClick={() => run("bots", bots, "5 students joined the window")}>
              Add 5 students to window
            </DemoBtn>
            <DemoBtn busy={busy === "reset"} onClick={() => run("reset", () => post("/admin/demo/reset"), "Demo data reset")}>
              Reset demo data
            </DemoBtn>
          </div>
          {clk && clk.next_events.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {clk.next_events.map((e) => (
                <button key={e.at} className="pill pill-x" onClick={() => run("t" + e.at, () => post("/admin/clock", { time: e.at }), `Clock set to ${e.at}`)}>
                  {e.at} · {e.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex flex-col gap-3">
          <LinkRow href="/admin/models/" icon={<BarChart3 size={24} />} title="Model view" sub="Forecasts with p10–p90, recommender metrics, zones" />
          <button className="card flex items-center gap-3 text-left" onClick={() => run("sw", connectSwiggy, "Opening Swiggy")}>
            <div className="ic">
              <Sparkles size={24} />
            </div>
            <div className="flex-1">
              <div className="font-extrabold">{sw?.connected ? "Swiggy connected" : "Connect Swiggy"}</div>
              <div className="m">Adapter mode: {sw?.mode ?? "…"} · history import uses your past orders only with consent</div>
            </div>
          </button>
          <div className="m px-1">API: {API_URL}</div>
        </div>
      </Body>
    </Screen>
  );
}

function DemoBtn({ children, onClick, busy }: { children: React.ReactNode; onClick: () => void; busy: boolean }) {
  return (
    <button onClick={onClick} disabled={busy} className="rounded-xl border border-line bg-soft px-2 py-2.5 text-[13px] font-bold">
      {busy ? "…" : children}
    </button>
  );
}

function LinkRow({ href, icon, title, sub }: { href: string; icon: React.ReactNode; title: string; sub: string }) {
  return (
    <Link href={href} className="card flex items-center gap-3">
      <div className="ic">{icon}</div>
      <div className="flex-1">
        <div className="font-extrabold">{title}</div>
        <div className="m">{sub}</div>
      </div>
      <ChevronRight size={20} className="text-mu" />
    </Link>
  );
}
