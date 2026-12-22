"use client";

import Link from "next/link";
import { useState } from "react";
import { Clock, Flame, Zap } from "lucide-react";
import { Body, EmptyCard, ErrorCard, Header, Loading, Screen, Veg } from "@/components/ui";
import { clock, mmss, rs } from "@/lib/api";
import { dishEmoji } from "@/lib/emoji";
import { useApi, useChannel, useCountdown } from "@/lib/hooks";
import type { Deal } from "@/lib/types";

const FILTERS = [
  { key: "all", label: "All", q: "" },
  { key: "veg", label: "Veg", q: "veg=true" },
  { key: "under", label: "Under ₹99", q: "under=99" },
  { key: "near", label: "< 2 km", q: "within_km=2" },
];

export default function DealsPage() {
  const [f, setF] = useState("all");
  const q = FILTERS.find((x) => x.key === f)!.q;
  const { data, error, mutate } = useApi<{ deals: Deal[]; closes_at: string | null; count: number }>(`/deals${q ? `?${q}` : ""}`, {
    refreshInterval: 20000,
  });
  const soonest = data?.deals.length ? Math.max(...data.deals.map((d) => d.seconds_to_last_order)) : null;
  const left = useCountdown(soonest);

  return (
    <Screen nav="campus">
      <Header title="Late Night Flash Deals" sub="Open daily after 9 PM · fresh food at 50% off" back="/">
        {data?.closes_at && (
          <div className="mt-3 flex items-center gap-2 rounded-xl bg-o/10 px-3 py-2.5 text-[13px] font-bold text-o3">
            <Clock size={16} />
            <span className="flex-1">Closes {clock(data.closes_at)}</span>
            <span>{mmss(left)} left</span>
          </div>
        )}
      </Header>
      <Body className="lg:items-stretch">
        <div className="wide -mx-3 flex gap-2 overflow-x-auto px-3">
          {FILTERS.map((x) => (
            <button key={x.key} onClick={() => setF(x.key)} className={`chip ${f === x.key ? "bg-o text-white" : "card !rounded-[20px] !px-3.5 !py-2"}`}>
              {x.label}
            </button>
          ))}
        </div>
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!data && !error && <Loading />}
        {data && data.deals.length === 0 && (
          <EmptyCard
            icon={<Zap size={24} />}
            title="No live deals right now"
            text="Flash deals open every night after 9 PM. In the demo, use Account → Jump to 9 PM."
          />
        )}
        {data?.deals.map((d) => <DealCard key={d.id} d={d} onLive={() => mutate()} />)}
      </Body>
    </Screen>
  );
}

function DealCard({ d, onLive }: { d: Deal; onLive: () => void }) {
  const [left, setLeft] = useState(d.qty_left);
  useChannel(`deal:${d.id}`, (m) => {
    if (typeof m.payload?.qty_left === "number") setLeft(m.payload.qty_left);
    if (m.event === "closed" || m.event === "cancelled") onLive();
  });
  const few = left <= Math.max(3, d.qty_total * 0.4);
  return (
    <Link href={`/deals/checkout/?id=${d.id}`} className="card overflow-hidden !p-0">
      <div className="relative flex h-[130px] items-center justify-center bg-o/8 text-[64px]">
        {dishEmoji(d.dish.name, d.restaurant.emoji)}
        <span className="pill absolute top-3 left-3 bg-r !text-xs text-white">{d.discount_pct}% OFF</span>
        <span className="pill pill-r absolute bottom-3 left-3 !bg-white">
          <Flame size={12} strokeWidth={2.5} />
          {left === 0 ? "Sold out" : few ? `Only ${left} left` : `${left} left`}
        </span>
      </div>
      <div className="px-3.5 py-3">
        <div className="text-base font-extrabold">{d.restaurant.name}</div>
        <div className="my-1 flex items-center gap-2">
          <Veg veg={d.dish.is_veg} />
          <span className="font-semibold">{d.dish.name}</span>
          <span className="font-extrabold text-r">{rs(d.price)}</span>
          <s className="m">{rs(d.original_price)}</s>
        </div>
        <div className="m">
          Order by {clock(d.times.last_order_at)}
          {d.distance_km != null ? ` · ${d.distance_km} km` : ""}
        </div>
      </div>
    </Link>
  );
}
