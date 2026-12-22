"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { MessageCircleHeart, RotateCcw, Send } from "lucide-react";
import { ErrorCard, Header, Loading, Screen, Veg, useToast } from "@/components/ui";
import { post, rsR } from "@/lib/api";
import { dishEmoji } from "@/lib/emoji";
import { useApi } from "@/lib/hooks";
import type { Win } from "@/lib/types";

type FoodCard = {
  label: string;
  reason: string;
  total: number;
  items: { dish_id: string; name: string; price: number; is_veg: boolean }[];
  restaurant: { id: string; name: string; eta_min: number };
  nutrition: { kcal: number; protein: number; fibre: number } | null;
};
type Msg = { role: "user" | "budieee"; text: string; ask?: string; at: string; cards?: FoodCard[]; chips?: string[] };

/** Budieee: chat about mood, money and diet, get real dishes back. */
export default function BudieeePage() {
  const { data, error, mutate } = useApi<{ messages: Msg[] }>("/budieee", { revalidateOnFocus: false });
  const { data: wins } = useApi<{ windows: Win[] }>("/windows");
  const pool = wins?.windows.find((w) => w.status === "open" && !w.deal);
  const [text, setText] = useState("");
  const [sending, setSending] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const toast = useToast();
  const messages = data?.messages ?? [];
  const chips = sending ? [] : (messages.at(-1)?.chips ?? []);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages.length, sending]);

  const send = async (msg: string) => {
    const m = msg.trim();
    if (!m || sending) return;
    setSending(m);
    setText("");
    try {
      await post("/budieee/chat", { message: m });
      await mutate();
    } catch (e) {
      setText(m); // keep what they typed
      toast.err(e);
    } finally {
      setSending(null);
    }
  };

  const restart = async () => {
    if (!confirm("Start over? Budieee forgets this chat, including any diet or allergy you mentioned.")) return;
    try {
      await mutate(post<{ messages: Msg[] }>("/budieee/clear"), { revalidate: false });
    } catch (e) {
      toast.err(e);
    }
  };

  return (
    <Screen pad={false}>
      {toast.node}
      <div className="flex h-dvh flex-col">
        <Header
          title="Budieee"
          sub="Your food friend, with opinions"
          back="/"
          right={
            <button onClick={restart} disabled={!!sending} className="flex items-center gap-1.5 text-[13px] font-extrabold text-o2">
              <RotateCcw size={15} /> Start over
            </button>
          }
        />
        <div className="flex-1 overflow-y-auto px-3 py-4 lg:px-8">
          <div role="log" aria-label="Chat with Budieee" className="mx-auto flex max-w-[720px] flex-col gap-3">
            {error && <ErrorCard error={error} retry={() => mutate()} />}
            {!data && !error && <Loading />}
            {messages.map((m, i) => (
              <Bubble key={`${m.at}-${i}`} m={m} poolId={pool?.id} />
            ))}
            {sending && (
              <>
                <Bubble m={{ role: "user", text: sending, at: "" }} />
                <div className="ml-10 animate-pulse text-xs font-semibold text-mu">Budieee is thinking with its stomach…</div>
              </>
            )}
            <div ref={end} />
          </div>
        </div>
        <div className="border-t border-line bg-white px-3 pt-2.5 pb-3 lg:px-8">
          <div className="mx-auto max-w-[720px]">
            {chips.length > 0 && (
              <div className="mb-2.5 flex gap-2 overflow-x-auto pb-0.5">
                {chips.map((c) => (
                  <button key={c} onClick={() => send(c)} className="chip bg-otint text-o3">
                    {c}
                  </button>
                ))}
              </div>
            )}
            <form
              className="flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                send(text);
              }}
            >
              <input
                value={text}
                onChange={(e) => setText(e.target.value)}
                maxLength={500}
                aria-label="Message Budieee"
                placeholder="Tired, ₹150 left, craving something cheesy"
                className="min-w-0 flex-1 rounded-2xl bg-soft px-4 py-3 text-sm font-medium outline-o"
              />
              <button aria-label="Send" disabled={!!sending || !text.trim()} className="btn-o flex size-11 shrink-0 items-center justify-center rounded-2xl">
                <Send size={18} />
              </button>
            </form>
            <div className="mt-2 text-center text-[11px] font-medium text-mu">Nutrition numbers are estimates, not medical advice.</div>
          </div>
        </div>
      </div>
    </Screen>
  );
}

function Bubble({ m, poolId }: { m: Msg; poolId?: string }) {
  if (m.role === "user")
    return <div className="max-w-[80%] self-end rounded-2xl rounded-br-md bg-o3 px-4 py-2.5 text-sm font-semibold break-words whitespace-pre-line text-white">{m.text}</div>;
  return (
    <div className="flex gap-2">
      <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-o/12 text-o2">
        <MessageCircleHeart size={17} />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <Said>{m.text}</Said>
        {m.cards?.map((c) => (
          <Suggestion key={c.items.map((i) => i.dish_id).join()} c={c} poolId={poolId} />
        ))}
        {m.ask && <Said>{m.ask}</Said>}
      </div>
    </div>
  );
}

const Said = ({ children }: { children: string }) => (
  <div className="max-w-[90%] self-start rounded-2xl rounded-tl-md border border-line bg-white px-4 py-2.5 text-sm font-medium break-words shadow-card">
    <Rich text={children} />
  </div>
);

// AI replies use a little markdown: **bold** and "- " bullets. Built as React elements, never as HTML.
const bold = (line: string) =>
  line.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i} className="font-bold">{part}</strong> : part));

function Rich({ text }: { text: string }) {
  const lines = text.replace(/\n{3,}/g, "\n\n").trim().split("\n");
  return (
    <>
      {lines.map((l, i) => {
        const b = l.match(/^\s*(?:[-*•]|\d+\.)\s+(.*)$/);
        if (b) return <div key={i} className="flex gap-2 pl-1"><span aria-hidden>•</span><span>{bold(b[1])}</span></div>;
        return l.trim() ? <p key={i}>{bold(l)}</p> : <div key={i} className="h-2" />;
      })}
    </>
  );
}

function Suggestion({ c, poolId }: { c: FoodCard; poolId?: string }) {
  const href = poolId ? `/windows/order/?id=${poolId}&r=${c.restaurant.id}&d=${c.items.map((i) => i.dish_id).join(",")}` : "/windows/";
  return (
    <div className="card flex items-center gap-3">
      <div className="th !size-14 !text-[26px]">{dishEmoji(c.items[0].name)}</div>
      <div className="min-w-0 flex-1">
        <span className="pill pill-o">{c.label}</span>
        {c.items.map((i) => (
          <div key={i.dish_id} className="mt-1 flex items-center gap-1.5 text-sm font-extrabold">
            <Veg veg={i.is_veg} />
            {i.name}
          </div>
        ))}
        <div className="m mt-0.5">{c.reason}</div>
        <div className="m mt-0.5">
          {c.restaurant.name} · {c.restaurant.eta_min} mins
          {c.nutrition && ` · est. ${c.nutrition.kcal} kcal, ${c.nutrition.protein} g protein, ${c.nutrition.fibre} g fibre`}
        </div>
      </div>
      <div className="flex shrink-0 flex-col items-end gap-2">
        <div className="font-extrabold">{rsR(c.total)}</div>
        <Link href={href} className="rounded-lg border border-line px-3.5 py-1.5 text-[13px] font-extrabold text-gd">
          {poolId ? "Order" : "Pool"}
        </Link>
      </div>
    </div>
  );
}
