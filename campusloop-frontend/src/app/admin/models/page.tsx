"use client";

import { useState } from "react";
import { Brain, LineChart, Map, Sparkles } from "lucide-react";
import { Body, ErrorCard, Header, Loading, Screen } from "@/components/ui";
import { GOLDEN_USERS, rsR } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { SLOT } from "@/lib/slots";
import type { Pick } from "@/lib/types";

type Models = {
  metrics: {
    sasrec?: { test: Record<string, number>; trained_at: string; config: Record<string, number> };
    leftover?: { metrics: { q50: { mae: number }; p10_p90_coverage: number; baseline_mae: number }; trained_at: string };
    window_demand?: { metrics: { mae: number; baseline_mae_last_week: number }; trained_at: string };
  };
  leftover_forecast: { restaurant_id: string; date: string; dishes: { dish_id: string; name: string; predicted_qty: number; p10: number; p90: number; suggested_discount: number }[] };
  zones: { id: string; name: string; pickup: [number, number] }[];
  window_demand: Record<string, { slots: { label: string; expected_joiners: number }[] }>;
};

const f2 = (n?: number) => (n == null ? "—" : n.toFixed(n < 1 ? 3 : 2));

/** Model view for judges: forecasts with p10–p90, recommender metrics, zones, demand. */
export default function ModelsPage() {
  const { data, error, mutate } = useApi<Models>("/admin/models");
  const [who, setWho] = useState("u_priya");
  const { data: ex } = useApi<{ user: string; recent_orders: string[]; picks: Pick[]; mode: string; history_len: number }>(
    `/admin/models/picks-explained?user_id=${who}`,
  );

  const m = data?.metrics;
  const fc = data?.leftover_forecast.dishes ?? [];
  const maxP90 = Math.max(1, ...fc.map((d) => d.p90));
  const zone = data ? Object.keys(data.window_demand)[0] : null;
  const slots = zone ? data!.window_demand[zone].slots : [];
  const maxSlot = Math.max(1, ...slots.map((s) => s.expected_joiners));

  return (
    <Screen>
      <Header title="Model view" sub="Trained on the synthetic campus" back="/demo/" />
      <Body>
        {error && <ErrorCard error={error} retry={() => mutate()} />}
        {!data && !error && <Loading />}
        {data && (
          <>
            <div className="grid grid-cols-3 gap-2">
              <Stat label="SASRec HitRate@4" value={f2(m?.sasrec?.test["menu_hr@4"])} sub={`popularity ${f2(m?.sasrec?.test["pop_menu_hr@4"])}`} />
              <Stat label="Leftover MAE" value={f2(m?.leftover?.metrics.q50.mae)} sub={`baseline ${f2(m?.leftover?.metrics.baseline_mae)}`} />
              <Stat label="Window MAE" value={f2(m?.window_demand?.metrics.mae)} sub={`last week ${f2(m?.window_demand?.metrics.baseline_mae_last_week)}`} />
            </div>

            <div className="card flex flex-col gap-2.5">
              <div className="flex items-center gap-2 font-extrabold">
                <LineChart size={18} className="text-o2" />
                Leftovers tonight · Punjabi Dhaba
              </div>
              <div className="m">
                LightGBM quantile forecast. Bar spans p10–p90, dot is p50. {Math.round((m?.leftover?.metrics.p10_p90_coverage ?? 0) * 100)}% of actuals fall
                inside the band.
              </div>
              {fc.map((d) => (
                <div key={d.dish_id} className="flex items-center gap-2 text-[13px]">
                  <span className="w-32 truncate font-semibold">{d.name}</span>
                  <div className="relative h-3 flex-1 rounded bg-soft">
                    <div
                      className="absolute top-0 h-3 rounded bg-o/30"
                      style={{ left: `${(d.p10 / maxP90) * 100}%`, width: `${((d.p90 - d.p10) / maxP90) * 100}%` }}
                    />
                    <div className="absolute top-0 size-3 -translate-x-1/2 rounded-full bg-o" style={{ left: `${(d.predicted_qty / maxP90) * 100}%` }} />
                  </div>
                  <span className="w-20 text-right font-bold">
                    {d.predicted_qty} <span className="m">
                      ({d.p10}–{d.p90})
                    </span>
                  </span>
                </div>
              ))}
            </div>

            {slots.length > 0 && (
              <div className="card flex flex-col gap-2">
                <div className="flex items-center gap-2 font-extrabold">
                  <Brain size={18} className="text-o2" />
                  Window demand · {data.zones.find((z) => z.id === zone)?.name}
                </div>
                <div className="m">Expected joiners per 20-minute slot (LightGBM, Poisson).</div>
                <div className="flex h-28 items-end gap-1">
                  {slots.map((s) => (
                    <div key={s.label} className="flex h-full flex-1 flex-col items-center justify-end" title={`${s.label}: ${s.expected_joiners.toFixed(1)}`}>
                      <div className="w-full rounded-t bg-o" style={{ height: `${(s.expected_joiners / maxSlot) * 100}%` }} />
                    </div>
                  ))}
                </div>
                <div className="flex justify-between text-[10px] text-mu">
                  <span>{slots[0].label.split(" – ")[0]}</span>
                  <span>{slots[slots.length - 1].label.split(" – ")[1]}</span>
                </div>
              </div>
            )}

            <div className="card flex flex-col gap-2">
              <div className="flex items-center gap-2 font-extrabold">
                <Map size={18} className="text-o2" />
                DBSCAN hostel zones
              </div>
              <div className="m">12 hostels clustered into {data.zones.length} delivery zones (haversine, 400 m). Pickup point is the medoid gate.</div>
              <div className="flex flex-wrap gap-1.5">
                {data.zones.map((z) => (
                  <span key={z.id} className="pill pill-o">
                    {z.name} · {z.pickup[0].toFixed(4)}, {z.pickup[1].toFixed(4)}
                  </span>
                ))}
              </div>
            </div>
          </>
        )}

        <div className="card flex flex-col gap-2.5">
          <div className="flex items-center gap-2 font-extrabold">
            <Sparkles size={18} className="text-o2" />
            Why these picks?
          </div>
          <div className="flex gap-2">
            {GOLDEN_USERS.map((u) => (
              <button key={u} onClick={() => setWho(`u_${u}`)} className={`chip !px-3 !py-1.5 capitalize ${who === `u_${u}` ? "bg-o text-white" : "bg-soft text-mu"}`}>
                {u}
              </button>
            ))}
          </div>
          {!ex ? (
            <div className="m">Loading…</div>
          ) : (
            <>
              <div className="m">
                {ex.user}&apos;s last orders ({ex.history_len} total, model: {ex.mode}): {ex.recent_orders.slice(-6).join(", ")}
              </div>
              {ex.picks.map((p) => {
                const s = SLOT[p.slot] ?? SLOT.new;
                return (
                  <div key={p.slot} className="flex items-center gap-2">
                    <span className={`pill ${s.cls}`}>
                      {s.icon}
                      {p.slot.toUpperCase()}
                    </span>
                    <div className="flex-1">
                      <div className="text-[13px] font-bold">
                        {p.name} · {rsR(p.price)}
                      </div>
                      <div className="m !text-[11px]">{p.reason}</div>
                    </div>
                  </div>
                );
              })}
            </>
          )}
        </div>
      </Body>
    </Screen>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div className="card !p-3">
      <div className="m !text-[11px]">{label}</div>
      <div className="text-xl font-extrabold text-o2">{value}</div>
      <div className="m !text-[10px]">{sub}</div>
    </div>
  );
}
