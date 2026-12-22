"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Camera, Clock, Link2, Lock, MessageCircle } from "lucide-react";
import { Avatar, Body, Cta, ErrorCard, Header, Loading, Screen, useToast } from "@/components/ui";
import { mmss, post } from "@/lib/api";
import { useApi, useChannel, useCountdown, useMe, useQueryParam } from "@/lib/hooks";
import type { Party } from "@/lib/types";

function inviteUrl(code: string) {
  return `${window.location.origin}/j/${code}`;
}

function mealName(p: Party) {
  const m = (p.constraints as { meal?: string }).meal || "party";
  return m.charAt(0).toUpperCase() + m.slice(1);
}

const STATUS_PILL: Record<string, string> = { Ready: "pill-g", Picking: "pill-o", Paid: "pill-g", Joined: "pill-x" };

export default function InvitePage() {
  const router = useRouter();
  const id = useQueryParam("id");
  const { data: me } = useMe();
  const { data: p, error, mutate } = useApi<Party>(id ? `/party/${id}` : null);
  useChannel(id ? `party:${id}` : null, () => mutate());
  const lock = useCountdown(p?.seconds_to_lock);
  const toast = useToast();
  const [joining, setJoining] = useState(false);

  if (id === null) return <Screen><Header title="Party Split" /><Body><ErrorCard error="No party selected." /></Body></Screen>;

  const amMember = !!p?.members.find((m) => m.user_id === me?.id);
  const url = p?.share ? (typeof window !== "undefined" ? inviteUrl(p.share.share_code) : p.share.url) : "";
  const msg = p ? `Join my CampusLoop party at ${p.restaurant?.name}: ${url}` : "";

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url);
      toast.show("Invite link copied");
    } catch {
      toast.show(url);
    }
  };
  const more = async () => {
    if (navigator.share) {
      try {
        await navigator.share({ title: "CampusLoop party", text: msg, url });
      } catch {
        /* closed */
      }
    } else copy();
  };
  const join = async () => {
    if (!p) return;
    setJoining(true);
    try {
      await post(`/party/${p.id}/join`, { consent_history: true });
      router.push(`/party/picks/?id=${p.id}`);
    } catch (e) {
      toast.err(e);
      setJoining(false);
    }
  };

  const waiting = p ? Math.max(0, p.size - p.members.length) : 0;
  const budget = p?.constraints.budget_per_head ? `₹${p.constraints.budget_per_head} each · ` : "";

  return (
    <Screen>
      {toast.node}
      <Header
        title={p ? `${mealName(p)} at ${p.restaurant?.name ?? "…"}` : "Party Split"}
        sub={p ? `Hosted by ${p.host.name} · ${budget}${p.size} people` : ""}
        back="/"
      />
      <Body>
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!p && !error && <Loading />}
        {p && (
          <>
            {p.share && (
              <div className="card flex flex-col gap-2.5">
                <div className="text-base font-extrabold">Invite your friends</div>
                <div className="m">Friends join with their own Swiggy account.</div>
                <button onClick={copy} className="flex rounded-xl border-[1.5px] border-dashed border-o bg-otint px-3.5 py-3 text-left font-bold text-o3">
                  <span className="flex-1">{p.share.display}</span>
                  <span className="font-extrabold">COPY</span>
                </button>
                <div className="flex gap-2.5">
                  <ShareBtn icon={<MessageCircle size={20} />} label="WhatsApp" href={`https://wa.me/?text=${encodeURIComponent(msg)}`} />
                  <ShareBtn icon={<Camera size={20} />} label="Instagram" onClick={copy} />
                  <ShareBtn icon={<Link2 size={20} />} label="More" onClick={more} />
                </div>
              </div>
            )}

            <div className="card flex flex-col gap-3">
              <div className="flex justify-between">
                <span className="text-base font-extrabold">Members</span>
                <span className="pill pill-g">
                  {p.joined_count} of {p.size} joined
                </span>
              </div>
              {p.members.map((m, i) => {
                const label = m.is_host ? `${m.name} (Host)` : m.user_id === me?.id ? `${m.name} (you)` : m.name;
                const item = m.items[0];
                const sub = item ? `Picked ${item.name}${m.items.length > 1 ? ` +${m.items.length - 1}` : ""}` : m.status === "Picking" ? "Choosing from 4 picks" : "Joined";
                return (
                  <div key={m.user_id} className={`flex items-center gap-3 ${m.dropped ? "opacity-50" : ""}`}>
                    <Avatar name={m.name} i={i} size={40} />
                    <div className="flex-1">
                      <div className="flex items-center gap-1.5">
                        <span className="text-[15px] font-extrabold">{label}</span>
                        {item && <span className={`veg ${item.is_veg ? "" : "nonveg"}`} />}
                      </div>
                      <div className="m">{m.dropped ? "Dropped (didn't pay in time)" : sub}</div>
                    </div>
                    <span className={`pill ${m.paid ? "pill-g" : STATUS_PILL[m.status] ?? "pill-x"}`}>{m.paid ? "Paid" : m.status}</span>
                  </div>
                );
              })}
              {Array.from({ length: waiting }).map((_, i) => (
                <div key={`w${i}`} className="flex items-center gap-3">
                  <Avatar name="?" color="#C4C6CF" size={40} />
                  <div className="flex-1">
                    <div className="text-[15px] font-extrabold text-mu">Friend {p.members.length + i + 1}</div>
                    <div className="m">Invite not opened yet</div>
                  </div>
                  <span className="pill pill-x">Waiting</span>
                </div>
              ))}
              {lock != null && (
                <div className="flex items-center gap-2 rounded-xl bg-otint p-3 text-xs font-semibold text-o3">
                  <Clock size={16} />
                  {lock > 0 ? `Cart locks in ${mmss(lock)}. Everyone picks before then.` : "Cart is locked. Anyone who didn't pick gets their budget pick."}
                </div>
              )}
            </div>

            <div className="card wide flex items-start gap-2 text-xs font-medium text-mu">
              <Lock size={18} className="shrink-0" />
              <span>Friends share only their past Swiggy orders, and only after they agree. No tracking by name or location.</span>
            </div>
          </>
        )}
      </Body>
      {p &&
        (amMember ? (
          p.status === "paying" || p.status === "ordered" ? (
            <Cta href={`/party/bill/?id=${p.id}`}>View group bill →</Cta>
          ) : (
            <Cta href={`/party/picks/?id=${p.id}`}>Pick my dish →</Cta>
          )
        ) : (
          <Cta onClick={join} disabled={joining}>
            {joining ? "Joining…" : "Join with my Swiggy orders →"}
          </Cta>
        ))}
    </Screen>
  );
}

function ShareBtn({ icon, label, href, onClick }: { icon: React.ReactNode; label: string; href?: string; onClick?: () => void }) {
  const cls = "flex flex-1 flex-col items-center gap-1 rounded-2xl bg-soft p-2.5 text-[11px] font-semibold text-mu";
  return href ? (
    <a className={cls} href={href} target="_blank" rel="noreferrer">
      {icon}
      {label}
    </a>
  ) : (
    <button className={cls} onClick={onClick}>
      {icon}
      {label}
    </button>
  );
}
