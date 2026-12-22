"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Gift, Lock, Sparkles } from "lucide-react";
import { Body, Cta, Divider, EmptyCard, ErrorCard, Header, Loading, Row, Screen, useToast } from "@/components/ui";
import { clock, mmss, post, rs, rsR } from "@/lib/api";
import { useApi, useCountdown, useQueryParam, useServerClock } from "@/lib/hooks";
import { SLOT } from "@/lib/slots";
import type { Bill, Pack, Party } from "@/lib/types";

export default function PackPage() {
  const router = useRouter();
  const id = useQueryParam("id");
  const { data: party } = useApi<Party>(id ? `/party/${id}` : null);
  const { data, error, mutate } = useApi<{ packs: Pack[]; reserved: Pack | null }>(id ? `/party-packs?party_id=${id}` : null);
  const { data: bill, mutate: mutateBill } = useApi<Bill>(id ? `/party/${id}/bill` : null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const pack = data?.reserved ?? data?.packs[0];
  const firstUntil = pack?.group_first_until;
  const sc = useServerClock();
  const holdBase = sc.ready ? sc.secondsUntil(firstUntil) : null;
  const hold = useCountdown(holdBase == null ? null : Math.max(0, Math.round(holdBase)));
  // The backend splits the pack among members who joined (dropped members excluded).
  const joined = party?.members.filter((m) => !m.dropped).length ?? 0;
  const n = joined || pack?.size || 1;
  const fees = bill?.fees.total ?? 0;
  const packEach = pack ? Math.round(pack.price / n) : 0;
  const feeEach = Math.round(fees / Math.max(1, n));
  const each = bill?.pack ? bill.rows[0]?.total ?? packEach + feeEach : packEach + feeEach;
  const withoutDeal = bill?.each_without_deal ?? (pack ? Math.round(pack.original_price / n) + feeEach : null);

  const reserve = async () => {
    if (!id) return;
    setBusy(true);
    try {
      await post(`/party/${id}/pack/reserve?pack_index=0`);
      await Promise.all([mutate(), mutateBill()]);
      router.push(`/party/bill/?id=${id}`);
    } catch (e) {
      toast.err(e);
      setBusy(false);
    }
  };

  const picks = party?.my_picks ?? [];
  const dealInside = picks.filter((p) => p.deal_id).length;

  return (
    <Screen>
      {toast.node}
      <Header
        title={`Party Split · ${party?.size ?? "…"} friends`}
        sub={pack ? `Deals are live · groups first till ${clock(firstUntil)}` : party?.restaurant?.name}
        back={id ? `/party/bill/?id=${id}` : "/"}
      />
      <Body>
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!data && !error && <Loading />}
        {data && !pack && (
          <EmptyCard
            icon={<Gift size={24} />}
            title="No Party Pack right now"
            text="Packs appear only while flash deals are live at your restaurant (after 9:15 PM in the demo)."
          />
        )}
        {pack && (
          <>
            <div className="card wide flex items-start gap-2 text-[13px] font-medium">
              <Sparkles size={18} className="shrink-0 text-o2" />
              <span>A flash deal matches your group&apos;s taste. Groups get first access till {clock(firstUntil)}.</span>
            </div>
            <div className="card flex flex-col gap-2 !border-[1.5px] !border-o">
              <div className="flex justify-between">
                <span className="pill pill-r">
                  <Gift size={12} />
                  PARTY PACK · {pack.discount_pct}% OFF
                </span>
                {pack.reserved ? (
                  <span className="pill pill-g">RESERVED</span>
                ) : hold != null && hold > 0 ? (
                  <span className="m flex items-center gap-1 !font-bold">
                    <Lock size={14} />
                    Held {mmss(hold)}
                  </span>
                ) : null}
              </div>
              <div className="text-2xl font-extrabold">{pack.title}</div>
              <div className="m !text-[13px]">
                {pack.summary}
                <br />
                {pack.restaurant} · made fresh today
              </div>
              <div>
                <span className="text-[28px] font-extrabold text-o2">{rs(pack.price)}</span> <s className="m !text-[15px]">{rs(pack.original_price)}</s>
              </div>
              {!pack.reserved && (
                <button className="btn-o rounded-[14px] p-[13px] text-center font-extrabold" onClick={reserve} disabled={busy}>
                  Reserve for the group
                </button>
              )}
            </div>

            {picks.length > 0 && (
              <div className="card flex flex-col gap-2.5">
                <div className="flex justify-between">
                  <span className="text-base font-extrabold">Your top 4</span>
                  {dealInside > 0 && <span className="text-[13px] font-extrabold text-o2">{dealInside} deal inside</span>}
                </div>
                {picks.map((p) => {
                  const s = SLOT[p.slot] ?? SLOT.new;
                  const short = { favourite: "FAV", similar: "SIMILAR", budget: "BUDGET", new: "NEW", deal: "DEAL" }[p.slot];
                  return (
                    <div key={p.slot + p.dish_id} className={`flex items-center gap-2.5 ${p.deal_id ? "rounded-[10px] bg-rtint p-2" : ""}`}>
                      <span className={`pill ${s.cls}`}>
                        {s.icon}
                        {short}
                      </span>
                      <span className="flex-1 text-[13px] font-semibold">
                        {p.name}
                        {p.deal_id ? " (deal)" : ""}
                      </span>
                      {p.deal_price != null && <s className="m">{rsR(p.price)}</s>}
                      <span className={`text-[13px] font-extrabold ${p.deal_price != null ? "text-rd" : ""}`}>{rsR(p.deal_price ?? p.price)}</span>
                    </div>
                  );
                })}
              </div>
            )}

            <div className="card flex flex-col gap-2">
              <div className="text-[15px] font-extrabold">Split on deal prices</div>
              <Row label={`Party Pack ${rs(pack.price)} ÷ ${n}${joined && joined < pack.size ? " joined so far" : ""}`} value={rs(packEach)} />
              <Row label={`Delivery + taxes ${rs(fees)} ÷ ${n}`} value={rs(feeEach)} />
              <Divider />
              <Row label="Each pays" value={rs(each)} strong />
              {withoutDeal != null && <div className="m !font-semibold !text-gd">{rs(withoutDeal)} each without the deal</div>}
            </div>
          </>
        )}
      </Body>
      {pack &&
        (pack.reserved ? (
          <Cta href={`/party/bill/?id=${id}`}>Go to the group bill →</Cta>
        ) : (
          <Cta onClick={reserve} disabled={busy}>
            {busy ? "Reserving…" : `Reserve · ${rs(each)} each`}
          </Cta>
        ))}
    </Screen>
  );
}
