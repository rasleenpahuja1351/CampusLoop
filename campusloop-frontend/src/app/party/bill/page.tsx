"use client";

import Link from "next/link";
import { useState } from "react";
import { Bike, CircleCheck, Gift } from "lucide-react";
import { Avatar, Bar, Body, Cta, Divider, ErrorCard, Header, Loading, Row, Screen, SplitCta, useToast } from "@/components/ui";
import { post, rs } from "@/lib/api";
import { useApi, useChannel, useMe, useQueryParam } from "@/lib/hooks";
import { payOrder, type PayOrder } from "@/lib/pay";
import type { Bill, Party } from "@/lib/types";

const STAGE: Record<string, string> = {
  ORDER_CONFIRMED: "Order confirmed",
  FOOD_PREPARING: "Food is being prepared",
  PICKED_UP: "Rider picked up your order",
  ARRIVING: "Arriving now",
  DELIVERED: "Delivered",
};

export default function BillPage() {
  const id = useQueryParam("id");
  const { data: me } = useMe();
  const { data: bill, error, mutate } = useApi<Bill>(id ? `/party/${id}/bill` : null);
  const { data: party, mutate: mutateParty } = useApi<Party>(id ? `/party/${id}` : null);
  const ordered = party?.status === "ordered";
  const { data: track } = useApi<{ orders: { orderId: string; orderStatus: string; etaText: string }[] }>(
    ordered ? `/party/${id}/track` : null,
    { refreshInterval: 10000 },
  );
  useChannel(id ? `party:${id}` : null, (m) => {
    if (m.event === "bill") mutate(m.payload as unknown as Bill, false);
    else mutate();
    mutateParty();
  });
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const mine = bill?.rows.find((r) => r.user_id === me?.id);
  const isHost = party?.host.id === me?.id;
  const allPaid = bill ? bill.paid_count === bill.member_count : false;
  const othersPaid = bill?.rows.filter((r) => r.paid && r.user_id !== me?.id).map((r) => r.name) ?? [];

  const pay = async () => {
    if (!id) return;
    setBusy(true);
    try {
      const order = await post<PayOrder>(`/party/${id}/pay`);
      await payOrder(order, `Your share at ${bill?.restaurant}`);
      toast.show("Paid. Thanks!");
      await mutate();
      await mutateParty();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const placeOrder = async () => {
    if (!id) return;
    setBusy(true);
    try {
      await post(`/party/${id}/order`);
      await mutateParty();
      toast.show("Group order placed on Swiggy");
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const finalize = async () => {
    if (!id) return;
    try {
      await post(`/party/${id}/finalize`);
      await mutate();
      await mutateParty();
    } catch (e) {
      toast.err(e);
    }
  };

  const items = bill?.rows.reduce((a, r) => a + r.items.reduce((b, i) => b + i.qty, 0), 0) ?? 0;

  return (
    <Screen>
      {toast.node}
      <Header
        title="Group bill"
        sub={bill ? `${bill.restaurant} · ${items + (bill.pack ? bill.pack.size : 0)} items · ${bill.carts_needed > 1 ? `${bill.carts_needed} carts` : "1 delivery"}` : ""}
        back={id ? `/party/picks/?id=${id}` : "/"}
      />
      <Body>
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!bill && !error && <Loading />}
        {bill && (
          <>
            {ordered && (
              <div className="card flex items-center gap-3 !border-g bg-gtint">
                <div className="ic !bg-white !text-gd">
                  <Bike size={24} />
                </div>
                <div className="flex-1">
                  <div className="font-extrabold text-gd">{STAGE[track?.orders[0]?.orderStatus ?? ""] ?? "Order placed"}</div>
                  <div className="m">
                    {track?.orders[0]?.etaText ? `ETA ${track.orders[0].etaText} · ` : ""}one delivery for {bill.member_count} people
                  </div>
                </div>
              </div>
            )}

            <div className="card flex flex-col gap-2.5">
              <div className="text-base font-extrabold">Who pays what</div>
              <div className="flex gap-2 text-[11px] font-bold text-mu2">
                <span className="flex-1">Person</span>
                <span className="w-12 text-right">Food</span>
                <span className="w-11 text-right">Shared</span>
                <span className="w-14 text-right">Pays</span>
              </div>
              <Divider />
              {bill.rows.map((r, i) => (
                <div key={r.user_id} className="flex items-center gap-2">
                  <Avatar name={r.name} i={i} />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-extrabold">
                      {r.name}
                      {r.user_id === me?.id ? " (you)" : ""}
                    </div>
                    <div className="m truncate !text-[11px]">
                      {r.items.length ? r.items.map((it) => (it.qty > 1 ? `${it.qty}× ${it.name}` : it.name)).join(", ") : bill.pack ? "Party Pack share" : "Still picking"}
                      {r.auto_picked ? " · auto-picked" : ""}
                    </div>
                  </div>
                  <span className="w-12 text-right text-[13px]">{rs(r.food)}</span>
                  <span className="w-11 text-right text-[13px] text-mu">{rs(r.shared)}</span>
                  <span className="w-14 text-right text-[15px] font-extrabold">{rs(r.total)}</span>
                </div>
              ))}
              <Divider />
              <Row label="Group total" value={rs(bill.group_total)} strong />
            </div>

            <div className="card flex flex-col gap-2">
              <div className="text-[15px] font-extrabold">Shared fees, split equally</div>
              {bill.pack && <Row label={`${bill.pack.title} (${bill.pack.summary})`} value={rs(bill.pack.price)} />}
              <Row label="Delivery fee" value={rs(bill.fees.delivery)} />
              <Row label="Taxes & charges" value={rs(bill.fees.taxes_and_charges)} />
              <Divider />
              <Row label={`${rs(bill.fees.total)} ÷ ${bill.member_count} people`} value={`${rs(bill.fees_each)} each`} strong tone="g" />
              {bill.each_without_deal != null && <div className="m !font-semibold !text-gd">{rs(bill.each_without_deal)} each without the deal</div>}
            </div>

            {!bill.pack && (party?.live_deals?.length ?? 0) > 0 && !ordered && (
              <Link href={`/party/pack/?id=${id}`} className="card flex items-center gap-3 !border-[1.5px] !border-o">
                <div className="ic">
                  <Gift size={24} />
                </div>
                <div className="flex-1">
                  <div className="font-extrabold">Party Pack available</div>
                  <div className="m">Flash deals are live here. Groups get first access.</div>
                </div>
              </Link>
            )}

            <div className="card flex flex-col gap-2.5">
              <div className="flex justify-between">
                <span className="text-[15px] font-extrabold">UPI payments</span>
                <span className="pill pill-g">
                  {bill.paid_count} of {bill.member_count} paid
                </span>
              </div>
              <Bar pct={(bill.paid_count / Math.max(1, bill.member_count)) * 100} color="var(--color-g)" />
              {[...bill.rows]
                .sort((a, b) => Number(b.paid) - Number(a.paid))
                .map((r) => (
                  <div key={r.user_id} className="flex items-center gap-2.5">
                    <Avatar name={r.name} i={bill.rows.indexOf(r)} size={28} />
                    <span className="flex-1 text-[13px] font-semibold">
                      {r.name}
                      {r.user_id === me?.id ? " (you)" : ""}
                    </span>
                    {r.paid ? (
                      <span className="pill pill-g">
                        <CircleCheck size={12} />
                        PAID
                      </span>
                    ) : r.user_id === me?.id ? (
                      <button className="pill pill-o" onClick={pay} disabled={busy}>
                        PAY NOW
                      </button>
                    ) : (
                      <span className="pill pill-x">PENDING</span>
                    )}
                  </div>
                ))}
              {isHost && !allPaid && !ordered && (
                <button className="m self-start underline" onClick={finalize}>
                  Apply the deadline rules now (auto-pick, drop non-payers)
                </button>
              )}
            </div>
          </>
        )}
      </Body>
      {bill && mine && !mine.paid && !ordered && (
        <SplitCta
          left={`${rs(mine.total)} · ${mine.name}'s share`}
          sub={othersPaid.length ? `${othersPaid.join(", ")} ${othersPaid.length > 1 ? "have" : "has"} paid` : "Pay your own share by UPI"}
          action={busy ? "PAYING…" : "PAY VIA UPI ›"}
          onClick={pay}
          disabled={busy || mine.total <= 0 || !mine.picked && !bill.pack}
        />
      )}
      {bill && isHost && allPaid && !ordered && (
        <Cta tone="g" onClick={placeOrder} disabled={busy}>
          {busy ? "Placing…" : "Everyone paid · Place group order"}
        </Cta>
      )}
      {bill && mine?.paid && !(isHost && allPaid) && !ordered && (
        <Cta tone="g" disabled>
          You&apos;ve paid · waiting for {bill.member_count - bill.paid_count} more
        </Cta>
      )}
    </Screen>
  );
}
