"use client";

import { useState } from "react";
import { CircleCheck, Home, Zap } from "lucide-react";
import { Bar, Body, Divider, ErrorCard, Header, Loading, Row, Screen, SplitCta, Veg, useToast } from "@/components/ui";
import { clock, post, rs } from "@/lib/api";
import { dishEmoji } from "@/lib/emoji";
import { useApi, useChannel, useMe, useQueryParam, useServerClock } from "@/lib/hooks";
import { payOrder, type PayOrder } from "@/lib/pay";
import type { Deal, Quote, Win } from "@/lib/types";

export default function DealCheckoutPage() {
  const id = useQueryParam("id");
  const { data: me } = useMe();
  const { data: d, error, mutate } = useApi<Deal>(id ? `/deals/${id}` : null);
  const [qty, setQty] = useState(1);
  const { data: quote, mutate: mutateQuote } = useApi<Quote>(id ? `/deals/${id}/quote?qty=${qty}` : null);
  const winId = quote?.window?.id;
  const { data: win, mutate: mutateWin } = useApi<Win>(winId ? `/windows/${winId}` : null);
  useChannel(id ? `deal:${id}` : null, () => mutate());
  const sc = useServerClock();
  const [busy, setBusy] = useState(false);
  const [paid, setPaid] = useState<{ to_pay: number; you_save: number } | null>(null);
  const toast = useToast();

  const joinWindow = async () => {
    if (!winId || win?.joined_by_me) return;
    try {
      await post(`/windows/${winId}/join`);
      await Promise.all([mutateWin(), mutateQuote()]);
    } catch (e) {
      toast.err(e);
    }
  };

  const checkout = async () => {
    if (!id) return;
    setBusy(true);
    try {
      const r = await post<{ quote: Quote; payment: PayOrder }>(`/deals/${id}/checkout?qty=${qty}`);
      await payOrder(r.payment, `${d?.dish.name} flash deal`);
      setPaid({ to_pay: r.quote.to_pay, you_save: r.quote.you_save });
      await mutate();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const sold = d ? d.qty_total - d.qty_left : 0;
  // Timeline: steps whose time has passed are done; the next one is "you are here".
  const times = d ? [d.times.live_at, d.times.last_order_at, d.times.pickup_at, null] : [];
  const idx = d ? times.findIndex((t) => t && (sc.secondsUntil(t) ?? 0) > 0) : -1;

  return (
    <Screen>
      {toast.node}
      <Header title={d?.restaurant.name ?? "Flash deal"} sub={d ? `Flash deal · order by ${clock(d.times.last_order_at)}` : ""} back="/deals/" />
      <Body>
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!d && !error && <Loading />}
        {paid && (
          <div className="card flex items-center gap-3 !border-g bg-gtint">
            <CircleCheck size={28} className="text-gd" />
            <div>
              <div className="font-extrabold text-gd">Order placed · {rs(paid.to_pay)} paid</div>
              <div className="m">You saved {rs(paid.you_save)} and kept food from going to waste.</div>
            </div>
          </div>
        )}
        {d && (
          <>
            <div className="card">
              <div className="flex items-center gap-3.5">
                <div className="th !size-24 !text-5xl">{dishEmoji(d.dish.name, d.restaurant.emoji)}</div>
                <div className="flex flex-col gap-1.5">
                  <span className="pill pill-r self-start">
                    <Zap size={12} />
                    FLASH DEAL · {d.discount_pct}% OFF
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Veg veg={d.dish.is_veg} />
                    <span className="text-base font-extrabold">{d.dish.name}</span>
                  </div>
                  <div>
                    <span className="text-[22px] font-extrabold">{rs(d.price)}</span> <s className="m">{rs(d.original_price)}</s>
                  </div>
                </div>
              </div>
              <div className="mt-3 mb-1.5 flex justify-between text-xs font-bold">
                <span className="text-rd">{d.qty_left === 0 ? "Sold out" : `Hurry, only ${d.qty_left} of ${d.qty_total} left`}</span>
                <span className="m">{sold} sold</span>
              </div>
              <Bar pct={(d.qty_left / Math.max(1, d.qty_total)) * 100} color="var(--color-r)" />
              <div className="mt-3 flex items-center justify-between">
                <span className="m">Quantity</span>
                <div className="flex items-center gap-3 rounded-lg border border-line px-3 py-1 font-extrabold text-g">
                  <button aria-label="Less" onClick={() => setQty((q) => Math.max(1, q - 1))}>
                    −
                  </button>
                  {qty}
                  <button aria-label="More" onClick={() => setQty((q) => Math.min(d.qty_left || 1, q + 1))}>
                    +
                  </button>
                </div>
              </div>
            </div>

            {quote?.window && (
              <button onClick={joinWindow} className="card flex items-center gap-3 !border-g !bg-gtint text-left">
                <div className="ic !bg-white !text-gd">
                  <Home size={24} />
                </div>
                <div className="flex-1">
                  <div className="text-sm font-extrabold">Add to {me?.hostel.name ?? "your hostel"} Community Order</div>
                  <div className="m">
                    Same rider as your hostel.{" "}
                    {win && win.fee_per_person < win.base_fee
                      ? `Delivery ${rs(win.fee_per_person)} instead of ${rs(win.base_fee)}.`
                      : `Delivery drops as more join (${win ? `${win.joined_count} in, ` : ""}now ${rs(win?.fee_per_person ?? quote.delivery)}).`}
                  </div>
                </div>
                <div className={`flex h-[26px] w-11 rounded-full p-[3px] ${win?.joined_by_me ? "justify-end bg-g" : "justify-start bg-off"}`}>
                  <div className="size-5 rounded-full bg-white" />
                </div>
              </button>
            )}

            <div className="card">
              <div className="mb-2.5 text-[15px] font-extrabold">Tonight&apos;s timeline</div>
              {d.timeline.map((t, i) => {
                const done = idx === -1 ? true : i < idx;
                const here = i === idx;
                const last = i === d.timeline.length - 1;
                return (
                  <div key={t.label} className="flex gap-3">
                    <div className="flex flex-col items-center">
                      <div
                        className={`size-3.5 rounded-full border-2 ${done ? "border-g bg-g" : here ? "border-o bg-white" : "border-off bg-white"}`}
                      />
                      {!last && <div className={`h-[22px] w-0.5 ${done ? "bg-g" : "bg-line"}`} />}
                    </div>
                    <div>
                      <div className={`text-[13px] font-extrabold ${done || here ? "text-tx" : "text-mu"}`}>{t.label}</div>
                      <div className={`m !text-[11px] ${here ? "!text-o2" : "!text-mu2"}`}>
                        {t.at}
                        {here ? " · you are here" : ""}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {quote && (
              <div className="card flex flex-col gap-2">
                <Row label="Item total" value={rs(quote.item_total)} />
                <Row label={win?.joined_by_me ? "Delivery (Community Order)" : "Delivery"} value={rs(quote.delivery)} />
                <Row label="Taxes & charges" value={rs(quote.taxes_and_charges)} />
                <Divider />
                <Row label="To pay" value={rs(quote.to_pay)} strong />
                <Row label="You save tonight" value={rs(quote.you_save)} tone="g" />
              </div>
            )}
          </>
        )}
      </Body>
      {d && quote && !paid && (
        <SplitCta
          left={`${qty} item${qty > 1 ? "s" : ""} | ${rs(quote.to_pay)}`}
          sub={`You save ${rs(quote.you_save)} tonight`}
          action={busy ? "PAYING…" : d.qty_left === 0 ? "SOLD OUT" : "PLACE ORDER ›"}
          onClick={checkout}
          disabled={busy || d.qty_left === 0 || d.status !== "live"}
        />
      )}
    </Screen>
  );
}
