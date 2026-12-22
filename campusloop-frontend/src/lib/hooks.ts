"use client";

import { useEffect, useEffectEvent, useState, useSyncExternalStore } from "react";
import useSWR, { SWRConfiguration } from "swr";
import { API, get, getUser } from "./api";

/** The demo user (X-Demo-User). Re-renders when it changes. */
export function useUserId(): string {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener("cl-user", cb);
      window.addEventListener("storage", cb);
      return () => {
        window.removeEventListener("cl-user", cb);
        window.removeEventListener("storage", cb);
      };
    },
    getUser,
    () => "rahul",
  );
}

/** GET an API path with SWR, keyed by the current user so switching users refetches. */
export function useApi<T = unknown>(path: string | null, opts?: SWRConfiguration) {
  const user = useUserId();
  return useSWR<T>(path ? [path, user] : null, ([p]: [string]) => get<T>(p), {
    revalidateOnFocus: true,
    ...opts,
  });
}

export function useMe() {
  return useApi<{
    id: string;
    name: string;
    hostel: { id: string; name: string; zone_id: string };
    diet: { veg: boolean };
    budget_band: number;
    spice_level: number;
    is_guest: boolean;
    dues: number;
  }>("/auth/me");
}

/** Read one query-string value on the client (static export has no server params). undefined until hydrated. */
export function useQueryParam(name: string): string | null | undefined {
  return useSyncExternalStore(
    (cb) => {
      window.addEventListener("popstate", cb);
      return () => window.removeEventListener("popstate", cb);
    },
    () => new URLSearchParams(window.location.search).get(name),
    () => undefined,
  );
}

/** Seconds counting down locally from a value the server gave us. */
export function useCountdown(seconds: number | null | undefined): number | null {
  const [el, setEl] = useState<{ key: number | null | undefined; e: number }>({ key: seconds, e: 0 });
  useEffect(() => {
    if (seconds == null) return;
    const t0 = Date.now();
    const id = setInterval(() => setEl({ key: seconds, e: (Date.now() - t0) / 1000 }), 1000);
    return () => clearInterval(id);
  }, [seconds]);
  if (seconds == null) return null;
  return Math.max(0, seconds - (el.key === seconds ? el.e : 0));
}

export type RealtimeMsg = { channel: string; event: string; payload: Record<string, unknown>; at?: string };

/**
 * Live updates for a backend channel (party:{id}, window:{id}, deal:{id}, zone:{id}:feed, user:{id}).
 * Uses Server-Sent Events from the API; if the stream drops, falls back to polling
 * /realtime/{channel}/last every 3 seconds, as the backend README describes.
 */
export function useChannel(channel: string | null | undefined, onEvent: (m: RealtimeMsg) => void) {
  const fire = useEffectEvent(onEvent);
  useEffect(() => {
    if (!channel) return;
    let es: EventSource | null = null;
    let poll: ReturnType<typeof setInterval> | null = null;
    let lastAt = "";
    let closed = false;
    const handle = (m: RealtimeMsg | null) => {
      if (!m || !m.event) return;
      if (m.at && m.at === lastAt) return;
      lastAt = m.at || "";
      fire(m);
    };
    const startPoll = () => {
      if (poll || closed) return;
      poll = setInterval(async () => {
        try {
          handle(await get<RealtimeMsg>(`/realtime/${encodeURIComponent(channel)}/last`));
        } catch {
          /* backend asleep; keep trying */
        }
      }, 3000);
    };
    try {
      es = new EventSource(`${API}/sse/${encodeURIComponent(channel)}`);
      es.onmessage = (e) => {
        try {
          handle(JSON.parse(e.data));
        } catch {
          /* ignore keepalives */
        }
      };
      es.onerror = () => {
        es?.close();
        es = null;
        startPoll();
      };
    } catch {
      startPoll();
    }
    return () => {
      closed = true;
      es?.close();
      if (poll) clearInterval(poll);
    };
  }, [channel]);
}

/**
 * The backend runs a demo clock (it can jump to 9 PM), so absolute times from the API must be
 * compared with server time, not the device clock. Returns a function: seconds until an ISO time.
 */
export function useServerClock() {
  const { data } = useSWR<{ offset: number }>(
    "health",
    async () => {
      const t0 = Date.now();
      const r = await fetch(`${API.replace(/\/api\/v1$/, "")}/health`).then((x) => x.json());
      return { offset: Date.parse(r.now) - (t0 + Date.now()) / 2 };
    },
    { refreshInterval: 60000 },
  );
  const off = data?.offset ?? 0;
  return {
    ready: !!data,
    now: () => Date.now() + off,
    secondsUntil: (iso: string | null | undefined) => (iso ? (Date.parse(iso) - (Date.now() + off)) / 1000 : null),
  };
}
