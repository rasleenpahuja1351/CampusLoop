"use client";

import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { SLOT } from "@/lib/slots";
import { Bar, Body, ErrorCard, Header, Loading, Screen, SplitCta, Veg, useToast } from "@/components/ui";
import { post, rs, rsR } from "@/lib/api";
import { dishEmoji } from "@/lib/emoji";
import { useApi, useChannel, useQueryParam } from "@/lib/hooks";
import type { Item, Party, Pick } from "@/lib/types";

type PicksRes = { member: string; picks: Pick[]; items: Item[]; budget: number; used: number; left: number; from_orders: number };
type MenuItem = { id: string; name: string; price: number; is_veg: boolean; category: string; deal_price: number | null; deal_id: string | null; fits_budget: boolean; fits_diet: boolean };


export default function PicksPage() {
  const id = useQueryParam("id");
  const { data: party } = useApi<Party>(id ? `/party/${id}` : null);
  const { data, error, mutate } = useApi<PicksRes>(id ? `/party/${id}/picks` : null);
  const [showMenu, setShowMenu] = useState(false);
  const { data: menu } = useApi<{ items: MenuItem[] }>(id && showMenu ? `/party/${id}/menu` : null);
  const [busy, setBusy] = useState<string | null>(null);
  const toast = useToast();
  useChannel(id ? `party:${id}` : null, (m) => {
    if (m.event === "bill" || m.event === "picks_ready") mutate();
  });

  const qtyOf = (dish: string) => data?.items.find((i) => i.dish_id === dish)?.qty ?? 0;

  const pick = async (dish_id: string, qty: number, replace: boolean, deal_id?: string | null) => {
    if (!id) return;
    setBusy(dish_id);
    try {
      await post(`/party/${id}/pick`, { dish_id, qty, replace, deal_id: deal_id ?? null });
      await mutate();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(null);
    }
  };

  const pct = data ? (data.used / Math.max(1, data.budget)) * 100 : 0;
  const count = data?.items.reduce((a, i) => a + i.qty, 0) ?? 0;
  const over = data ? data.used > data.budget : false;
  const restEmoji = party?.restaurant?.emoji;

  return (
    <Screen>
      {toast.node}
      <Header
        title={data ? `Picks for ${data.member}` : "Your picks"}
        sub={data ? `${data.from_orders ? `From your last ${data.from_orders} orders · ` : ""}budget ${rs(data.budget)}` : party?.restaurant?.name}
        back={id ? `/party/invite/?id=${id}` : "/"}
      />
      <Body className="lg:items-stretch">
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!data && !error && <Loading label="Finding your 4 picks…" />}
        {data && (
          <>
            <div className="card wide">
              <div className="flex justify-between text-[13px] font-bold">
                <span>
                  {rs(data.used)} of {rs(data.budget)} used
                </span>
                <span className={over ? "text-rd" : "text-gd"}>{over ? `${rs(data.used - data.budget)} over` : `${rs(data.left)} left`}</span>
              </div>
              <div className="mt-2">
                <Bar pct={pct} color={over ? "var(--color-r)" : "var(--color-o)"} />
              </div>
            </div>

            {data.picks.map((p) => {
              const s = SLOT[p.slot] ?? SLOT.new;
              const q = qtyOf(p.dish_id);
              return (
                <div key={p.slot + p.dish_id} className={`card flex items-start gap-3 ${p.slot === "deal" ? "!border-r/30" : ""}`}>
                  <div className="flex-1">
                    <div className="flex items-center gap-1.5">
                      <Veg veg={p.is_veg} />
                      <span className={`pill ${s.cls}`}>
                        {s.icon}
                        {s.label}
                      </span>
                    </div>
                    <div className="mt-1.5 mb-0.5 text-base font-extrabold">{p.name}</div>
                    {p.deal_price != null ? (
                      <div className="text-sm">
                        <span className="font-extrabold text-rd">{rsR(p.deal_price)}</span> <s className="m">{rsR(p.price)}</s>
                      </div>
                    ) : (
                      <div className="text-sm font-extrabold">{rsR(p.price)}</div>
                    )}
                    <div className="m mt-1">{p.reason}</div>
                  </div>
                  <div className="relative pb-3">
                    <div className="th !size-24 !text-5xl">{dishEmoji(p.name, restEmoji)}</div>
                    {q > 0 ? (
                      <div className="absolute inset-x-2 -bottom-0 flex items-center justify-between rounded-[10px] bg-white px-2 py-1.5 font-extrabold text-g shadow-[0_4px_12px_rgba(0,0,0,.08)]">
                        <button aria-label="Less" disabled={q <= 1 || !!busy} onClick={() => pick(p.dish_id, q - 1, false, p.deal_id)}>
                          −
                        </button>
                        <span>{q}</span>
                        <button aria-label="More" disabled={!!busy} onClick={() => pick(p.dish_id, q + 1, false, p.deal_id)}>
                          +
                        </button>
                      </div>
                    ) : (
                      <button
                        disabled={!!busy}
                        onClick={() => pick(p.dish_id, 1, true, p.deal_id)}
                        className="absolute inset-x-2 -bottom-0 rounded-[10px] bg-white p-1.5 text-center font-extrabold text-g shadow-[0_4px_12px_rgba(0,0,0,.08)]"
                      >
                        {busy === p.dish_id ? "…" : "ADD"}
                      </button>
                    )}
                  </div>
                </div>
              );
            })}

            <button className="card wide flex items-center justify-between text-sm font-extrabold text-o2" onClick={() => setShowMenu((v) => !v)}>
              Browse the full menu
              <ChevronDown size={18} className={showMenu ? "rotate-180" : ""} />
            </button>
            {showMenu && !menu && <Loading />}
            {showMenu && menu && (
              <div className="card wide flex flex-col gap-3">
                {menu.items
                  .filter((m) => m.fits_diet)
                  .map((m) => {
                    const q = qtyOf(m.id);
                    return (
                      <div key={m.id} className="flex items-center gap-3">
                        <Veg veg={m.is_veg} />
                        <div className="flex-1">
                          <div className="text-sm font-bold">{m.name}</div>
                          <div className="m">
                            {m.deal_price != null ? (
                              <>
                                <span className="font-bold text-rd">{rsR(m.deal_price)}</span> <s>{rsR(m.price)}</s>
                              </>
                            ) : (
                              rsR(m.price)
                            )}
                            {!m.fits_budget && " · over budget"}
                          </div>
                        </div>
                        <button
                          disabled={!!busy}
                          onClick={() => pick(m.id, q + 1, false, m.deal_id)}
                          className="rounded-lg border border-line px-3.5 py-1.5 text-[13px] font-extrabold text-g"
                        >
                          {q ? `${q} +` : "ADD"}
                        </button>
                      </div>
                    );
                  })}
              </div>
            )}
          </>
        )}
      </Body>
      {data && (
        <SplitCta
          left={`${count} item${count === 1 ? "" : "s"} | ${rs(data.used)}`}
          sub="Your share, before shared fees"
          action="VIEW GROUP CART ›"
          href={`/party/bill/?id=${id}`}
        />
      )}
    </Screen>
  );
}
