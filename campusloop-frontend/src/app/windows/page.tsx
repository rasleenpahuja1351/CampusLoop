"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Bike, Home, Trophy, Users } from "lucide-react";
import { AvatarStack, Bar, Body, TierBar, Cta, EmptyCard, ErrorCard, Header, Loading, Screen, Scroller, Veg, useToast } from "@/components/ui";
import { mmss, post, rs } from "@/lib/api";
import { dishEmoji } from "@/lib/emoji";
import { useApi, useChannel, useCountdown, useMe, useQueryParam } from "@/lib/hooks";
import type { Win } from "@/lib/types";

type Rest = { id: string; name: string; emoji: string; eta_min: number; distance_km: number; rating: number; sponsored?: boolean; sponsor_offer?: string | null };

export default function WindowPage() {
  const router = useRouter();
  const qid = useQueryParam("id");
  const wantDeal = useQueryParam("deal");
  const { data: list, error: listErr } = useApi<{ windows: Win[] }>(qid === null ? "/windows" : null);
  const auto = list ? (wantDeal ? list.windows.find((w) => w.deal) : (list.windows.find((w) => !w.deal) ?? list.windows[0])) : undefined;
  const id = qid || auto?.id || null;

  const { data: w, error, mutate } = useApi<Win>(id ? `/windows/${id}` : null);
  useChannel(id ? `window:${id}` : null, () => mutate());
  const toast = useToast();
  const [busy, setBusy] = useState(false);

  const join = async () => {
    if (!w) return;
    setBusy(true);
    try {
      if (!w.joined_by_me) await post(`/windows/${w.id}/join`);
      await mutate();
      if (!w.deal) router.push(`/windows/order/?id=${w.id}`);
      else toast.show("You're in. Add a deal below; delivery is the window fee.");
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const noWindows = qid === null && list && list.windows.length === 0;

  const start = async () => {
    setBusy(true);
    try {
      const res = await post<Win>("/windows/start");
      router.push(`/windows/?id=${res.id}`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen>
      {toast.node}
      {w?.deal ? (
        <Header title="Flash Deal Order" sub={`${w.zone.pickup.replace(/ gate$/i, "")} · late night flash deals + one rider`} back="/" />
      ) : (
        <Header title="Community Order" sub={w ? `${w.zone.name} · Pickup at ${w.zone.pickup}` : ""} back="/" />
      )}
      <Body>
        {(error || listErr) && <ErrorCard error={error || listErr} retry={() => mutate()} />}
        {noWindows && (
          <EmptyCard
            icon={<Home size={24} />}
            title="No Community Order open at your hostel"
            text="Start one for everyone at your drop point. Order even one item; once the group order reaches the free-delivery amount, one rider brings it all."
            action={
              <button onClick={start} disabled={busy} className="btn-o mt-1 rounded-cta px-5 py-3 text-sm font-extrabold">
                {busy ? "Starting…" : "Start a Community Order"}
              </button>
            }
          />
        )}
        {!w && !error && !noWindows && <Loading />}
        {w && (w.deal ? <DealWindow w={w} /> : <HostelWindow w={w} onChange={() => mutate()} />)}
      </Body>
      {w &&
        (w.pool?.locked ? (
          <Cta tone="g" disabled>
            Locked · next order opens in {w.pool.cooldown_minutes} min
          </Cta>
        ) : w.joined_by_me ? (
          w.deal ? (
            <Cta tone="g" disabled>
              You&apos;re in · {rs(w.fee_per_person)} delivery
            </Cta>
          ) : (
            <Cta href={`/windows/order/?id=${w.id}`}>Order your food →</Cta>
          )
        ) : (
          <Cta onClick={join} disabled={busy || w.status !== "open"}>
            {w.status !== "open" ? "Not open yet" : w.deal ? "Join Flash Deal Order" : "Join & order"}
          </Cta>
        ))}
    </Screen>
  );
}

function LiveHead({ w, big }: { w: Win; big?: boolean }) {
  const left = useCountdown(w.status === "open" ? w.seconds_left : w.seconds_to_open);
  const open = w.status === "open";
  return (
    <>
      <div className="flex justify-between">
        <span className={`pill ${open ? "pill-r" : "pill-x"}`}>● {open ? "LIVE" : "UPCOMING"}{!big ? ` ${w.label}` : ""}</span>
        <span className="m !font-extrabold">{big ? `${w.label}` : `${open ? "Closes in" : "Opens in"} ${mmss(left)}`}</span>
      </div>
      {big && (
        <div className="my-1.5 text-[40px] font-extrabold">
          {mmss(left)} <span className="text-[13px] font-semibold text-mu">{open ? "left to join" : "until it opens"}</span>
        </div>
      )}
    </>
  );
}

/** Pool progress: open until the group order reaches the free-delivery amount, then locked. */
function PoolHead({ w, onPlace, busy }: { w: Win; onPlace: () => void; busy: boolean }) {
  const next = w.next_window && !w.next_window.deal ? w.next_window : null;
  const toOpen = useCountdown(w.status === "scheduled" ? w.seconds_to_open : (next?.seconds_to_open ?? null));
  const p = w.pool;
  if (!p) return null;
  if (p.locked) {
    const r = p.rewards;
    return (
      <div className="mb-3 flex flex-col gap-2 rounded-2xl bg-g/10 p-3">
        <span className="pill pill-g self-start">🔒 ORDER PLACED · {rs(r?.group_total ?? p.group_total)} group order</span>
        <div className="text-lg font-extrabold text-gd">One rider is bringing everything to {w.zone.pickup}.</div>
        {r && (
          <div className="flex flex-col gap-1 text-[13px] font-semibold">
            {r.free_delivery && <span>🛵 Free delivery for everyone</span>}
            {r.dessert && (
              <span>
                🍨 Free dessert for <b>{r.dessert.name}</b>, the top order ({rs(r.dessert.order_total)})
              </span>
            )}
            {r.discount && <span>🏷️ {r.discount.pct}% off for everyone, back as credit</span>}
          </div>
        )}
        <div className="m">
          {next ? (
            <>
              Next Community Order opens in <b>{mmss(toOpen)}</b>.{" "}
              <Link href={`/windows/?id=${next.id}`} className="font-extrabold text-o2 underline">
                See it
              </Link>
            </>
          ) : (
            `A new Community Order opens ${p.cooldown_minutes} minutes after this one.`
          )}
        </div>
      </div>
    );
  }
  return (
    <div className="mb-3 flex flex-col gap-2">
      <div className="flex justify-between">
        <span className={`pill ${w.status === "open" ? "pill-r" : "pill-x"}`}>● {w.status === "open" ? "OPEN" : "NEXT ORDER"}</span>
        <span className="m !font-extrabold">{w.status === "open" ? "Keeps growing until someone places it" : `Opens in ${mmss(toOpen)}`}</span>
      </div>
      <div className="text-[34px] leading-tight font-extrabold">
        {rs(p.group_total)} <span className="text-[15px] font-semibold text-mu">group order</span>
      </div>
      <TierBar total={p.group_total} tiers={p.tiers} />
      <div className="text-xs font-bold text-o2">
        {p.next_tier
          ? p.next_tier.key === "free_delivery"
            ? `${rs(p.next_tier.more)} more for free delivery. Then anyone can place the group order.`
            : `${rs(p.next_tier.more)} more unlocks ${p.next_tier.key === "dessert" ? "a free dessert for the top order" : p.next_tier.label}.`
          : "Every reward unlocked."}{" "}
        Rewards are paid for by the restaurants.
      </div>
      {p.can_place && w.joined_by_me && (
        <button onClick={onPlace} disabled={busy} className="btn-g rounded-cta py-3 text-sm font-extrabold">
          {busy ? "Placing…" : `Place the group order now · ${rs(p.group_total)}`}
        </button>
      )}
    </div>
  );
}

function HostelWindow({ w, onChange }: { w: Win; onChange: () => void }) {
  const { data: rests } = useApi<{ restaurants: Rest[] }>(`/windows/${w.id}/restaurants`);
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const place = async () => {
    setBusy(true);
    try {
      await post(`/windows/${w.id}/place`);
      onChange();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="card">
        {toast.node}
        <PoolHead w={w} onPlace={place} busy={busy} />
        <div className="flex items-center">
          <AvatarStack names={w.avatars} total={w.joined_count} />
          <span className="ml-2.5 font-extrabold">
            {w.joined_count} student{w.joined_count === 1 ? "" : "s"} joined
          </span>
        </div>
        <div className="mt-3 flex items-center rounded-2xl bg-g/10 p-3">
          <div className="flex-1">
            <div className="text-xs font-semibold text-gd">Delivery fee</div>
            <span className="text-2xl font-extrabold text-gd">
              {!w.pool || w.pool.group_total >= w.pool.target ? "Free" : `Free from ${rs(w.pool.target)}`}
            </span>{" "}
            <s className="text-mu">{rs(w.base_fee)}</s>
          </div>
          <Bike size={32} className="text-gd" />
        </div>
      </div>

      <div className="card">
        <div className="mb-1.5 text-[15px] font-extrabold">How a Community Order works</div>
        <div className="m">
          Order even one ₹70 item, no padding your cart. When everyone&apos;s orders together reach {w.pool ? rs(w.pool.target) : "₹249"}, delivery is free
          and anyone in the group can place the order. Keep growing for more: a free dessert for the top order at ₹499, and 10% off for everyone at
          ₹599 (the order is placed automatically then). Rewards are paid for by the restaurants. One rider brings it all to {w.zone.pickup}, and a
          new Community Order opens {w.pool?.cooldown_minutes ?? 5} minutes later.
        </div>
      </div>

      {rests && rests.restaurants.length > 0 && (
        <>
          <Scroller
            title="Order from any restaurant"
            extra={
              <Link href={`/windows/order/?id=${w.id}`} className="mr-1 text-[13px] font-extrabold whitespace-nowrap text-o2 hover:text-o3">
                See all
              </Link>
            }
          >
            {rests.restaurants.slice(0, 8).map((r) => (
              <Link key={r.id} href={`/windows/order/?id=${w.id}&r=${r.id}`} className="card w-32 shrink-0 !p-2">
                <div className="th relative !h-24 !w-full !text-5xl">
                  {r.emoji}
                  {r.sponsored && <span className="pill pill-x absolute top-1.5 left-1.5 !bg-white !text-[10px]">Sponsored</span>}
                </div>
                <div className="mt-2 truncate text-[13px] font-extrabold">{r.name}</div>
                <div className="m !text-[11px]">{r.sponsored && r.sponsor_offer ? r.sponsor_offer : `${r.distance_km} km`}</div>
              </Link>
            ))}
          </Scroller>
        </>
      )}

    </>
  );
}

function DealWindow({ w }: { w: Win }) {
  const { data: me } = useMe();
  const { data: lb } = useApi<{ leaderboard: { hostel_id: string; hostel: string; kg: number }[] }>("/leaderboard", { refreshInterval: 30000 });
  const d = w.deal!;
  const curStep = [...d.steps].reverse().find((s) => w.joined_count >= s.joined);
  const target = d.next_step ? w.joined_count + d.next_step.more_needed : d.steps[d.steps.length - 1].joined;
  const rows = lb?.leaderboard ?? [];
  const mine = rows.find((r) => r.hostel_id === me?.hostel.id);
  const sorted = [...rows].sort((a, b) => b.kg - a.kg);
  const top = sorted.slice(0, 3);
  if (mine && !top.includes(mine)) top[2] = mine;
  const max = Math.max(1, ...top.map((r) => r.kg));
  return (
    <>
      <div className="card">
        <LiveHead w={w} />
        <div className="mt-2.5 flex items-center">
          <AvatarStack names={w.avatars} total={w.joined_count} />
          <span className="ml-2.5 text-[15px] font-extrabold">
            {w.joined_count} joined · {rs(w.fee_per_person)} delivery
          </span>
        </div>
      </div>

      <div className="card">
        <div className="mb-2.5 text-[15px] font-extrabold">More people, bigger discount</div>
        <div className="flex gap-2">
          {d.steps.map((s) => {
            const on = s === curStep;
            const done = curStep && s.joined < curStep.joined;
            return (
              <div key={s.joined} className={`flex-1 rounded-[14px] p-2.5 text-center ${on ? "border-[1.5px] border-o bg-otint" : "bg-soft"}`}>
                <div className="m">{s.joined} joined</div>
                <div className={`font-extrabold ${on ? "text-o2" : done ? "text-gd" : ""}`}>{Math.round(s.discount * 100)}% off</div>
              </div>
            );
          })}
        </div>
        {d.next_step && (
          <>
            <div className="mt-3 mb-1.5 flex justify-between text-xs font-bold">
              <span>
                {d.next_step.more_needed} more → {Math.round(d.next_step.discount * 100)}% off everything
              </span>
              <span className="text-o2">
                {w.joined_count}/{target}
              </span>
            </div>
            <Bar pct={(w.joined_count / Math.max(1, target)) * 100} />
          </>
        )}
      </div>

      <div className="card flex flex-col gap-3">
        <div className="flex justify-between">
          <span className="text-base font-extrabold">Tonight&apos;s deals</span>
          <span className="text-[13px] font-extrabold text-o2">
            {new Set(d.deals.map((x) => x.restaurant)).size} restaurant{new Set(d.deals.map((x) => x.restaurant)).size === 1 ? "" : "s"}
          </span>
        </div>
        {d.deals.map((x) => (
          <div key={x.deal_id} className="flex items-center gap-3">
            <div className="th !size-12 !rounded-xl !text-2xl">{dishEmoji(x.dish)}</div>
            <div className="flex-1">
              <div className="flex items-center gap-1.5">
                <Veg veg />
                <span className="text-sm font-extrabold">{x.dish}</span>
              </div>
              <span className="text-[13px] font-extrabold text-rd">{rs(x.price)}</span> <s className="m">{rs(x.original_price)}</s>
              <span className="m"> · {x.qty_left} left</span>
            </div>
            <Link href={`/deals/checkout/?id=${x.deal_id}`} className="rounded-lg border border-line px-3.5 py-1.5 text-[13px] font-extrabold text-g">
              ADD
            </Link>
          </div>
        ))}
      </div>

      {top.length > 0 && (
        <div className="card flex flex-col gap-2.5">
          <div className="flex items-center gap-1.5 text-[15px] font-extrabold">
            <Trophy size={18} className="text-o2" />
            {mine ? `${mine.hostel} saved ${mine.kg} kg of food` : "Food saved tonight"}
          </div>
          {top.map((r) => (
            <div key={r.hostel_id}>
              <div className="mb-1 flex justify-between text-[13px]">
                <span className={r === mine ? "font-extrabold" : "font-semibold"}>{r.hostel}</span>
                <span className={`font-extrabold ${r === mine ? "text-o2" : ""}`}>{r.kg} kg</span>
              </div>
              <Bar pct={(r.kg / max) * 100} color={r === mine ? "var(--color-o)" : "var(--color-off)"} />
            </div>
          ))}
        </div>
      )}
      <div className="m flex items-center gap-1.5 px-1">
        <Users size={12} /> One rider picks up every order in this window.
      </div>
    </>
  );
}
