"use client";

import { useState } from "react";
import Link from "next/link";
import { ShieldAlert, Star } from "lucide-react";
import { Body, Divider, ErrorCard, Header, Loading, Row, Screen, SplitCta, Veg, useToast } from "@/components/ui";
import { post, rs, rsR } from "@/lib/api";
import { useApi, useQueryParam } from "@/lib/hooks";
import { payOrder, type PayOrder } from "@/lib/pay";
import type { Win } from "@/lib/types";

type Rest = {
  id: string;
  name: string;
  emoji: string;
  eta_min: number;
  distance_km: number;
  rating: number;
  cuisines: string[];
  sponsored?: boolean;
  sponsor_offer?: string | null;
};
type MenuItem = { id: string; name: string; price: number; is_veg: boolean; category: string; deal_price: number | null };
type OrderRes = {
  window_order_id: string;
  item_total: number;
  delivery: number;
  taxes_and_charges: number;
  to_pay: number;
  payment: PayOrder | null;
  payment_method?: "upi" | "cod";
  note: string;
};

/** Order your own food inside a hostel window (everyone orders separately, one rider). */
export default function WindowOrderPage() {
  const id = useQueryParam("id");
  const r0 = useQueryParam("r");
  const [picked, setRid] = useState<string | null | undefined>(undefined);
  const rid = picked === undefined ? (r0 ?? null) : picked;
  const { data: w } = useApi<Win>(id ? `/windows/${id}` : null);
  const { data: rests, error } = useApi<{ restaurants: Rest[] }>(id ? `/windows/${id}/restaurants` : null);
  const { data: menu } = useApi<{ items: MenuItem[] }>(rid ? `/restaurants/${rid}/menu` : null);
  const d0 = useQueryParam("d"); // dishes picked elsewhere (Budieee), comma separated
  const [edited, setCart] = useState<Record<string, number> | null>(null);
  const cart = edited ?? Object.fromEntries((d0 ?? "").split(",").filter(Boolean).map((d) => [d, 1]));
  const [done, setDone] = useState<OrderRes | null>(null);
  const [busy, setBusy] = useState(false);
  const [method, setMethod] = useState<"upi" | "cod">("upi");
  const [cancelMsg, setCancelMsg] = useState<string | null>(null);
  const toast = useToast();

  const cancel = async () => {
    if (!done) return;
    try {
      const r = await post<{ message: string }>(`/windows/orders/${done.window_order_id}/cancel`);
      setCancelMsg(r.message);
    } catch (e) {
      toast.err(e);
    }
  };

  const rest = rests?.restaurants.find((r) => r.id === rid);
  const items = menu?.items.filter((m) => cart[m.id]) ?? [];
  const total = items.reduce((a, m) => a + m.price * cart[m.id], 0);
  const count = Object.values(cart).reduce((a, b) => a + b, 0);
  const taxes = Math.round(total * 0.05) + 2; // menu prices are rupees; mirrors backend GST 5% + ₹2 platform fee
  const toPay = total + (w?.fee_per_person ?? 0) / 100 + taxes;

  const add = (dish: string, d: number) => setCart((c) => ({ ...(c ?? cart), [dish]: Math.max(0, ((c ?? cart)[dish] ?? 0) + d) }));

  const place = async () => {
    if (!id || !rid) return;
    setBusy(true);
    try {
      if (w && !w.joined_by_me) await post(`/windows/${id}/join`);
      const res = await post<OrderRes>(`/windows/${id}/order`, {
        restaurant_id: rid,
        payment_method: method,
        items: Object.entries(cart)
          .filter(([, q]) => q > 0)
          .map(([dish_id, qty]) => ({ dish_id, qty })),
      });
      if (res.payment) await payOrder(res.payment, `Community Order · ${rest?.name}`);
      setDone(res);
      setCancelMsg(null);
      setCart({});
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen>
      {toast.node}
      <Header
        title={rest ? rest.name : "Order from any restaurant"}
        sub={w ? `Community Order · ${w.zone.pickup}` : ""}
        back={id ? `/windows/?id=${id}` : "/"}
        right={
          rid ? (
            <button className="text-[13px] font-extrabold text-o2" onClick={() => setRid(null)}>
              Change
            </button>
          ) : undefined
        }
      />
      <Body>
        {error && <ErrorCard error={error} />}
        {done && (
          <div className="card flex flex-col gap-2 !border-g bg-gtint">
            <div className="font-extrabold text-gd">Order placed in the window</div>
            <Row label="Item total" value={rs(done.item_total)} />
            <Row label="Handling fee" value={rs(done.delivery)} />
            <Row label="Taxes & charges" value={rs(done.taxes_and_charges)} />
            <Divider />
            <Row label={done.payment_method === "cod" ? "Pay in cash at drop-off" : "Paid"} value={rs(done.to_pay)} strong />
            <div className="m">{done.note}</div>
            <Link href={`/windows/?id=${id}`} className="text-[13px] font-extrabold text-o2 underline">
              See how close the group is to free delivery
            </Link>
            {cancelMsg ? (
              <div className="rounded-xl bg-rtint p-2.5 text-[13px] font-bold text-rd">
                {cancelMsg}{" "}
                <Link href="/account/" className="underline">
                  Go to Account
                </Link>
              </div>
            ) : (
              <button onClick={cancel} className="self-start text-[13px] font-extrabold text-rd underline">
                {done.payment_method === "cod" ? "Cancel / refuse this COD order" : "Cancel order"}
              </button>
            )}
          </div>
        )}
        {count > 0 && !done && w && (
          <div className="card flex flex-col gap-2">
            <div className="text-[15px] font-extrabold">Bill details</div>
            <Row label="Item total" value={rsR(total)} />
            <Row label="Delivery fee" value={<span className="text-gd">FREE</span>} />
            <Row label="Handling fee" value={rs(w.fee_per_person)} />
            <Row label="GST & platform fee" value={rsR(taxes)} />
            <Divider />
            <Row label="To pay" value={rsR(toPay)} strong />
          </div>
        )}
        {rid && menu && !done && (
          <div className="card flex flex-col gap-2">
            <div className="text-[15px] font-extrabold">Payment</div>
            <div className="flex gap-2">
              {(
                [
                  ["upi", "Pay online (UPI)"],
                  ["cod", "Cash on delivery"],
                ] as const
              ).map(([k, l]) => (
                <button
                  key={k}
                  onClick={() => setMethod(k)}
                  className={`flex-1 rounded-2xl p-2.5 text-[13px] font-bold ${method === k ? "border-[1.5px] border-o bg-otint text-o2" : "bg-soft text-mu"}`}
                >
                  {l}
                </button>
              ))}
            </div>
            {method === "cod" && (
              <div className="m flex items-start gap-1.5 !text-rd">
                <ShieldAlert size={14} className="mt-0.5 shrink-0" />
                COD orders in a pool can&apos;t be cancelled. If you refuse it anyway, the amount is locked as dues on your account and must be
                cleared before your next order.
              </div>
            )}
          </div>
        )}
        {!rid &&
          (rests ? (
            rests.restaurants.map((r) => (
              <button key={r.id} onClick={() => {
                  if (r.id !== r0) setCart({}); // a cart holds one kitchen's dishes
                  setRid(r.id);
                }}
                className="card flex items-center gap-3 text-left">
                <div className="th">{r.emoji}</div>
                <div className="flex-1">
                  <div className="flex items-center gap-1.5 font-extrabold">
                    {r.name}
                    {r.sponsored && <span className="pill pill-x !text-[10px]">Sponsored</span>}
                  </div>
                  {r.sponsored && r.sponsor_offer && <div className="text-xs font-bold text-o2">{r.sponsor_offer}</div>}
                  <div className="m flex items-center gap-1">
                    <Star size={12} className="text-gd" />
                    {r.rating} · {r.eta_min} mins · {r.distance_km} km
                  </div>
                </div>
              </button>
            ))
          ) : (
            <Loading />
          ))}
        {rid && !menu && <Loading />}
        {rid && menu && (
          <div className="card flex flex-col gap-3">
            {menu.items.map((m) => (
              <div key={m.id} className="flex items-center gap-3">
                <Veg veg={m.is_veg} />
                <div className="flex-1">
                  <div className="text-sm font-bold">{m.name}</div>
                  <div className="m">{rsR(m.price)}</div>
                </div>
                {cart[m.id] ? (
                  <div className="flex items-center gap-3 rounded-lg border border-line px-2.5 py-1 font-extrabold text-g">
                    <button aria-label="Less" onClick={() => add(m.id, -1)}>
                      −
                    </button>
                    {cart[m.id]}
                    <button aria-label="More" onClick={() => add(m.id, 1)}>
                      +
                    </button>
                  </div>
                ) : (
                  <button onClick={() => add(m.id, 1)} className="rounded-lg border border-line px-3.5 py-1.5 text-[13px] font-extrabold text-g">
                    ADD
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </Body>
      {count > 0 && (
        <SplitCta
          left={`${count} item${count === 1 ? "" : "s"} | ${rsR(total)}`}
          sub={`To pay ${rsR(toPay)} · ${method === "cod" ? "cash on delivery" : "UPI"}`}
          action={busy ? "PLACING…" : "PLACE ORDER ›"}
          onClick={place}
          disabled={busy}
        />
      )}
    </Screen>
  );
}
