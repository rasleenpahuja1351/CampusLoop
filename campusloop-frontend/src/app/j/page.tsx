"use client";

import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
import useSWR from "swr";
import { Lock, Users } from "lucide-react";
import { Avatar, Body, Cta, ErrorCard, Header, Loading, Screen, useToast } from "@/components/ui";
import { get, mmss, post } from "@/lib/api";
import { useCountdown, useMe } from "@/lib/hooks";

type Landing = {
  party_id: string;
  host: { id: string; name: string };
  restaurant: { name: string; emoji: string; rating: number; eta_min: number } | null;
  chips: { key: string; label: string }[];
  members: { name: string; status: string }[];
  status: string;
  seconds_to_lock: number | null;
  privacy: string;
};

/** Invite landing for /j/<code> (rewritten here by _redirects or the 404 fallback). */
function readCode(): string {
  const fromPath = window.location.pathname.split("/").filter(Boolean)[1];
  return (new URLSearchParams(window.location.search).get("code") || fromPath || "").toUpperCase();
}

export default function JoinPage() {
  const router = useRouter();
  const code = useSyncExternalStore(
    () => () => {},
    readCode,
    () => null,
  );
  const { data, error } = useSWR<Landing>(code ? `/party/join/${code}` : null, (p: string) => get<Landing>(p));
  const [consent, setConsent] = useState(true);
  const [busy, setBusy] = useState(false);
  const { data: me } = useMe();
  const lock = useCountdown(data?.seconds_to_lock);
  const toast = useToast();

  const join = async () => {
    if (!data) return;
    setBusy(true);
    try {
      await post(`/party/${data.party_id}/join`, { consent_history: consent });
      router.push(`/party/picks/?id=${data.party_id}`);
    } catch (e) {
      // Already a member (for example the host opening their own link): go to the party.
      if (String((e as Error).message).toLowerCase().includes("already")) router.push(`/party/invite/?id=${data.party_id}`);
      else toast.err(e);
      setBusy(false);
    }
  };

  return (
    <Screen>
      {toast.node}
      <Header title="You're invited" sub={code ? `swiggy.in/loop/${code}` : ""} back="/" />
      <Body>
        {error ? <ErrorCard error={error} /> : null}
        {code === "" && <ErrorCard error="This invite link is missing its code." />}
        {!data && !error && code !== "" && <Loading />}
        {data && (
          <>
            <div className="card flex items-center gap-3">
              <div className="th !size-[72px] !text-[36px]">{data.restaurant?.emoji ?? "🍽️"}</div>
              <div className="flex-1">
                <div className="m">{data.host.name} is ordering from</div>
                <div className="text-lg font-extrabold">{data.restaurant?.name}</div>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {data.chips.map((c) => (
                    <span key={c.key} className={`pill ${c.key.startsWith("veg") ? "pill-g" : "pill-o"}`}>
                      {c.label}
                    </span>
                  ))}
                </div>
              </div>
            </div>
            <div className="card flex flex-col gap-3">
              <div className="flex items-center gap-2 font-extrabold">
                <Users size={18} className="text-o2" />
                Already in
              </div>
              {data.members.map((m, i) => (
                <div key={i} className="flex items-center gap-3">
                  <Avatar name={m.name} i={i} />
                  <span className="flex-1 font-semibold">{m.name}</span>
                  <span className={`pill ${m.status === "Ready" ? "pill-g" : "pill-o"}`}>{m.status}</span>
                </div>
              ))}
              {lock != null && <div className="m">Cart locks in {mmss(lock)}.</div>}
            </div>
            <label className="card flex cursor-pointer items-start gap-3">
              <input type="checkbox" className="mt-1 size-5 accent-[#FC8019]" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
              <div>
                <div className="text-sm font-extrabold">Use my past Swiggy orders for picks</div>
                <div className="m">{data.privacy}</div>
              </div>
            </label>
            <div className="m flex items-center gap-1.5 px-1">
              <Lock size={12} /> Joining as {me?.name ?? "…"}. Switch person in Account.
            </div>
          </>
        )}
      </Body>
      {data && (
        <Cta onClick={join} disabled={busy}>
          {busy ? "Joining…" : "Join & see my 4 picks →"}
        </Cta>
      )}
    </Screen>
  );
}
