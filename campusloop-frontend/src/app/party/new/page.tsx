"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ArrowUp, CircleCheck, Leaf, Sparkles, Star, Users, Zap } from "lucide-react";
import { Body, ErrorCard, Header, Loading, Screen, useToast } from "@/components/ui";
import { patch, post } from "@/lib/api";
import { useApi, useQueryParam } from "@/lib/hooks";
import type { Candidate, Chip, Party } from "@/lib/types";

const EXAMPLES = ["Dinner for 4, ₹200 each, one veg person", "Late-night snacks for 6 under ₹1200", "Lunch for 3, ₹150 each, all veg"];

export default function PlanPage() {
  const router = useRouter();
  const qid = useQueryParam("id");
  const [created, setCreated] = useState<string | null>(null);
  const partyId = created ?? qid ?? null;
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const [follow, setFollow] = useState("");
  const toast = useToast();

  const { data: party, error, mutate } = useApi<Party>(partyId ? `/party/${partyId}` : null);

  useEffect(() => {
    if (party && party.status !== "planning") router.replace(`/party/invite/?id=${party.id}`);
  }, [party, router]);

  const plan = async (t: string) => {
    if (!t.trim()) return;
    setBusy(true);
    try {
      const p = await post<Party>("/party/plan", { text: t });
      setCreated(p.id);
      mutate(p, false);
      window.history.replaceState(null, "", `/party/new/?id=${p.id}`);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const sendFollow = async () => {
    if (!party || !follow.trim()) return;
    setBusy(true);
    try {
      const r = await post<{ reply: string }>(`/party/${party.id}/chat`, { message: follow });
      setFollow("");
      await mutate();
      toast.show(r.reply);
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const editChip = async (key: string, value: number) => {
    if (!party) return;
    try {
      const p = await patch<Party>(`/party/${party.id}/constraints`, { [key]: value });
      mutate(p, false);
    } catch (e) {
      toast.err(e);
    }
  };

  const choose = async () => {
    if (!party) return;
    const rid = chosen || party.candidates.find((c) => c.best_match)?.id || party.candidates[0]?.id;
    if (!rid) return;
    setBusy(true);
    try {
      await post(`/party/${party.id}/choose`, { restaurant_id: rid });
      router.push(`/party/invite/?id=${party.id}`);
    } catch (e) {
      toast.err(e);
      setBusy(false);
    }
  };

  const best = party?.candidates.find((c) => (chosen ? c.id === chosen : c.best_match)) ?? party?.candidates[0];
  const agentMsgs = party?.agent_log ?? [];

  return (
    <Screen pad={false}>
      {toast.node}
      <Header title="Party Split" sub="Order together, pay separately" back="/" />
      <Body className="pb-48 lg:!flex lg:max-w-3xl lg:!items-stretch">
        {!partyId && (
          <>
            <div className="card flex flex-col gap-2.5">
              <div className="flex items-center gap-1.5 text-xs font-extrabold text-o2">
                <Sparkles size={14} />
                Budieee
              </div>
              <div className="text-sm font-medium">Tell me who&apos;s eating and your budget. I&apos;ll find places where everyone can eat.</div>
              <div className="flex flex-wrap gap-2">
                {EXAMPLES.map((e) => (
                  <button key={e} className="chip border border-line bg-soft text-left !text-xs" onClick={() => plan(e)} disabled={busy}>
                    {e}
                  </button>
                ))}
              </div>
            </div>
            {busy && <Loading label="Searching Swiggy and solving for your group…" />}
          </>
        )}

        {partyId && !party && !error && <Loading label="Searching Swiggy and solving for your group…" />}
        {error && <ErrorCard error={error} retry={() => mutate()} />}

        {party && (
          <>
            <div className="self-end rounded-[18px_18px_4px_18px] bg-o px-3.5 py-2.5 text-sm font-semibold text-white">{party.raw_request}</div>
            {agentMsgs.map((m, i) =>
              m.role === "user" ? (
                i > 0 && (
                  <div key={i} className="self-end rounded-[18px_18px_4px_18px] bg-o px-3.5 py-2.5 text-sm font-semibold text-white">
                    {m.text}
                  </div>
                )
              ) : (
                <div key={i} className="card">
                  <div className="flex items-center gap-1.5 text-xs font-extrabold text-o2">
                    <Sparkles size={14} />
                    Budieee
                  </div>
                  <div className="mt-1.5 mb-2 text-sm font-medium">{m.text}</div>
                  {i === 0 && <ChipRow chips={party.chips} onEdit={editChip} />}
                </div>
              ),
            )}
            {party.candidates.length === 0 && (
              <div className="card text-sm font-semibold text-mu">No place fits everyone yet. Try a bigger budget or fewer veg-only constraints.</div>
            )}
            {party.candidates.map((c) => (
              <RestaurantCard key={c.id} c={c} selected={best?.id === c.id} onClick={() => setChosen(c.id)} />
            ))}
          </>
        )}
      </Body>

      <div className="fixed inset-x-0 bottom-0 z-30 mx-auto w-full max-w-[430px] rounded-t-[20px] bg-white px-3 pt-3 pb-6 lg:right-8 lg:left-auto lg:mx-0 lg:mb-6 lg:max-w-[440px] lg:rounded-[20px] shadow-[0_-2px_12px_rgba(0,0,0,.06)]">
        <form
          className="mb-2.5 flex items-center rounded-3xl border border-line py-2 pr-2 pl-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (partyId) sendFollow();
            else plan(text);
          }}
        >
          <input
            className="flex-1 bg-transparent text-sm outline-none placeholder:text-mu"
            placeholder={partyId ? "Change the plan… e.g. make it ₹250 each" : "Dinner for 4, ₹200 each, one veg person"}
            value={partyId ? follow : text}
            onChange={(e) => (partyId ? setFollow(e.target.value) : setText(e.target.value))}
          />
          <button type="submit" disabled={busy} aria-label="Send" className="flex size-8 items-center justify-center rounded-full bg-o text-white">
            <ArrowUp size={16} />
          </button>
        </form>
        {party && best && (
          <button onClick={choose} disabled={busy} className="btn-o w-full rounded-2xl p-[15px] text-center font-extrabold">
            Pick {best.name} &amp; invite
          </button>
        )}
      </div>
    </Screen>
  );
}

function ChipRow({ chips, onEdit }: { chips: Chip[]; onEdit: (k: string, v: number) => void }) {
  const [editing, setEditing] = useState<string | null>(null);
  const [val, setVal] = useState("");
  const icon = (k: string) =>
    k === "size" ? <Users size={12} /> : k.startsWith("veg") || k.startsWith("jain") ? <Leaf size={12} /> : <Zap size={12} />;
  return (
    <div className="flex flex-wrap gap-1.5">
      {chips.map((c) =>
        editing === c.key ? (
          <form
            key={c.key}
            onSubmit={(e) => {
              e.preventDefault();
              const n = parseInt(val, 10);
              if (!Number.isNaN(n)) onEdit(c.key, n);
              setEditing(null);
            }}
          >
            <input
              autoFocus
              inputMode="numeric"
              className="pill w-20 border border-o bg-white text-tx outline-none"
              value={val}
              onChange={(e) => setVal(e.target.value)}
              onBlur={() => setEditing(null)}
            />
          </form>
        ) : (
          <button
            key={c.key}
            title="Tap to fix"
            className={`pill ${c.key.startsWith("veg") || c.key.startsWith("jain") ? "pill-g" : "pill-o"}`}
            onClick={() => {
              setEditing(c.key);
              setVal((c.label.match(/\d+/) || [""])[0]);
            }}
          >
            {icon(c.key)}
            {c.label}
          </button>
        ),
      )}
    </div>
  );
}

function RestaurantCard({ c, selected, onClick }: { c: Candidate; selected: boolean; onClick: () => void }) {
  return (
    <button onClick={onClick} className={`card flex items-start gap-3 text-left ${selected ? "!border-[1.5px] !border-o" : ""}`}>
      <div className="th !size-[72px] !text-[36px]">{c.emoji}</div>
      <div className="flex flex-1 flex-col gap-[3px]">
        <div className="flex items-center gap-1.5">
          <span className="text-base font-extrabold">{c.name}</span>
          {c.best_match && <span className="pill pill-g">BEST MATCH</span>}
        </div>
        <div className="m flex items-center gap-1">
          <Star size={12} className="text-gd" />
          {c.rating} · {c.eta_min} mins · {c.distance_km} km
        </div>
        <div className="m flex items-center gap-1 !font-bold !text-gd">
          <CircleCheck size={13} />
          {c.reason}
        </div>
        <div className="m flex items-center gap-1">
          <Leaf size={13} />
          {c.detail}
        </div>
        {selected && c.fit_reason && <div className="m mt-0.5 italic">{c.fit_reason}</div>}
      </div>
    </button>
  );
}
