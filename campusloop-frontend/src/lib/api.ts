"use client";

/** Thin client for the CampusLoop FastAPI backend (all paths under /api/v1). */

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const API = `${API_URL}/api/v1`;

const USER_KEY = "cl_user";
export const GOLDEN_USERS = ["rahul", "priya", "aman", "sneha"] as const;

export function getUser(): string {
  if (typeof window === "undefined") return "rahul";
  return localStorage.getItem(USER_KEY) || "rahul";
}

export function setUser(id: string) {
  localStorage.setItem(USER_KEY, id);
  window.dispatchEvent(new Event("cl-user"));
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function headers(json: boolean): HeadersInit {
  const h: Record<string, string> = { "X-Demo-User": getUser() };
  const token = typeof window !== "undefined" ? localStorage.getItem("cl_token") : null;
  if (token) h.Authorization = `Bearer ${token}`;
  if (json) h["content-type"] = "application/json";
  return h;
}

async function handle<T>(res: Response): Promise<T> {
  const text = await res.text();
  const data = text ? JSON.parse(text) : {};
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map((x) => x.msg).join(", ") : res.statusText;
    throw new ApiError(res.status, msg || "Something went wrong");
  }
  return data as T;
}

export async function get<T = unknown>(path: string): Promise<T> {
  return handle<T>(await fetch(`${API}${path}`, { headers: headers(false), cache: "no-store" }));
}

export async function post<T = unknown>(path: string, body?: unknown): Promise<T> {
  return handle<T>(
    await fetch(`${API}${path}`, {
      method: "POST",
      headers: headers(body !== undefined),
      body: body !== undefined ? JSON.stringify(body) : undefined,
    }),
  );
}

export async function patch<T = unknown>(path: string, body: unknown): Promise<T> {
  return handle<T>(
    await fetch(`${API}${path}`, { method: "PATCH", headers: headers(true), body: JSON.stringify(body) }),
  );
}

export async function put<T = unknown>(path: string, body: unknown): Promise<T> {
  return handle<T>(await fetch(`${API}${path}`, { method: "PUT", headers: headers(true), body: JSON.stringify(body) }));
}

export async function del<T = unknown>(path: string): Promise<T> {
  return handle<T>(await fetch(`${API}${path}`, { method: "DELETE", headers: headers(false) }));
}

/* ---------- money and time ---------- */

/** Paise (backend money unit) to "₹140". */
export function rs(paise: number | null | undefined): string {
  if (paise == null) return "—";
  return `₹${Math.round(paise / 100).toLocaleString("en-IN")}`;
}

/** Rupees (picks and menu use rupee floats) to "₹140". */
export function rsR(rupees: number | null | undefined): string {
  if (rupees == null) return "—";
  return `₹${Math.round(rupees).toLocaleString("en-IN")}`;
}

/** "10:15 PM" from an ISO time (demo clock times are already IST). */
export function clock(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(iso)
    .toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" })
    .toUpperCase();
}

/** "12:40" from seconds. */
export function mmss(sec: number | null | undefined): string {
  if (sec == null || sec < 0) return "00:00";
  const s = Math.floor(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  return h ? `${h}:${pad(m)}:${pad(r)}` : `${pad(m)}:${pad(r)}`;
}

export const AV_COLORS = ["#FC8019", "#E8700F", "#C25A06", "#5B6070", "#0F8A65", "#C42A36"];
export const avColor = (i: number) => AV_COLORS[i % AV_COLORS.length];
export const initial = (name?: string) => (name || "?").trim().charAt(0).toUpperCase();
