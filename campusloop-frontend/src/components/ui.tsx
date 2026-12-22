"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, CircleDot, GraduationCap, Home, MessageCircleHeart, ShoppingCart, Timer, User, Users, Utensils, Zap } from "lucide-react";
import { avColor, initial } from "@/lib/api";

/** Phone-width app column on mobile; sidebar + wide two-column layout on desktop (lg and up). */
export function Screen({ children, nav, pad = true }: { children: ReactNode; nav?: "campus" | "account"; pad?: boolean }) {
  return (
    <div className="min-h-dvh lg:pl-[248px]">
      <DesktopNav />
      <div className="mx-auto min-h-dvh w-full max-w-[430px] bg-app sm:my-0 sm:shadow-phone lg:max-w-[1080px] lg:bg-transparent lg:shadow-none">
        {children}
        {pad && <div className="h-32" />}
        {nav && <BottomNav active={nav} />}
      </div>
    </div>
  );
}

const DESK_LINKS = [
  { href: "/", label: "Home", icon: Home },
  { href: "/windows/", label: "Community Order", icon: Timer },
  { href: "/budieee/", label: "Budieee", icon: MessageCircleHeart },
  { href: "/party/new/", label: "Party Split", icon: Users },
  { href: "/deals/", label: "Late Night Flash Deals", icon: Zap },
  { href: "/account/", label: "Account", icon: User },
];

const ACCOUNT_MENU = [
  ["settings", "Profile"],
  ["orders", "Orders"],
  ["favourites", "Favourites"],
  ["payments", "Payments"],
] as const;

/** Desktop-only left sidebar; the phone layout keeps the bottom nav. */
function DesktopNav() {
  const path = usePathname() || "/";
  const on = (href: string) => (href === "/" ? path === "/" : path.startsWith(href.replace(/\/$/, "")));
  return (
    <aside className="fixed inset-y-0 left-0 z-40 hidden w-[248px] flex-col gap-1 border-r border-line bg-white px-4 py-6 lg:flex">
      <Link href="/" className="mb-5 flex items-center gap-2.5 px-2">
        <span className="flex size-10 items-center justify-center rounded-2xl bg-o text-white shadow-og">
          <GraduationCap size={22} />
        </span>
        <span>
          <span className="block text-lg leading-tight font-extrabold text-o2">CampusLoop</span>
          <span className="m block">by Swiggy</span>
        </span>
      </Link>
      {DESK_LINKS.map(({ href, label, icon: Icon }) => {
        const link = (
          <Link
            key={href}
            href={href}
            className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-bold ${on(href) ? "bg-o/12 text-o2" : "text-mu hover:text-o2"}`}
          >
            <Icon size={18} />
            {label}
          </Link>
        );
        if (href !== "/account/") return link;
        // like swiggy.com's profile menu: hover the item and a small menu fades in beside it
        return (
          <div key={href} className="group relative">
            {link}
            <div className="invisible absolute top-0 left-full z-50 ml-2 w-44 rounded-xl border border-line bg-white py-2 opacity-0 shadow-phone transition-all duration-200 group-focus-within:visible group-focus-within:opacity-100 group-hover:visible group-hover:opacity-100">
              {ACCOUNT_MENU.map(([tab, text]) => (
                <Link key={tab} href={`/account/?tab=${tab}`} className="block px-4 py-2 text-sm font-semibold text-tx hover:text-o2">
                  {text}
                </Link>
              ))}
            </div>
          </div>
        );
      })}
      <div className="mt-auto rounded-2xl bg-otint p-3 text-xs font-semibold text-o3">
        Order together. Save together. Waste less food.
      </div>
    </aside>
  );
}

/** White header with back button, title and subtitle (Clean UI v3 `.hd`). */
export function Header({
  title,
  sub,
  back = true,
  right,
  children,
}: {
  title: ReactNode;
  sub?: ReactNode;
  back?: boolean | string;
  right?: ReactNode;
  children?: ReactNode;
}) {
  const router = useRouter();
  return (
    <header className="sticky top-0 z-20 rounded-b-[20px] border-b border-line bg-white px-4 pt-3 pb-4 shadow-card lg:rounded-none lg:px-8 lg:pt-5">
      <div className="flex items-center gap-3">
        {back && (
          <button
            aria-label="Back"
            onClick={() => (typeof back === "string" ? router.push(back) : history.length > 1 ? router.back() : router.push("/"))}
            className="flex size-9 items-center justify-center rounded-xl bg-o/12 text-o2"
          >
            <ArrowLeft size={20} strokeWidth={2} />
          </button>
        )}
        <div className="min-w-0 flex-1">
          <div className="truncate text-lg font-extrabold">{title}</div>
          {sub && <div className="truncate text-xs font-medium text-mu">{sub}</div>}
        </div>
        {right}
      </div>
      {children}
    </header>
  );
}

export function Body({ children, className = "" }: { children: ReactNode; className?: string }) {
  // desktop: a two-column grid so cards line up in rows; give a child the "wide" class to span both columns
  return (
    <main className={`flex flex-col gap-3 px-3 pt-3.5 lg:grid lg:grid-cols-2 lg:items-start lg:gap-5 lg:px-8 lg:pt-6 lg:[&>.wide]:col-span-2 lg:[&>a:not(.flex)]:block ${className}`}>
      {children}
    </main>
  );
}

/** Fixed call-to-action at the bottom of the screen. */
export function Cta({
  children,
  onClick,
  href,
  tone = "o",
  disabled,
  className = "",
}: {
  children: ReactNode;
  onClick?: () => void;
  href?: string;
  tone?: "o" | "g";
  disabled?: boolean;
  className?: string;
}) {
  const cls = `block w-full rounded-cta p-4 text-center text-[15px] font-extrabold ${tone === "o" ? "btn-o" : "btn-g"} ${className}`;
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 mx-auto w-full max-w-[430px] px-3 pb-4 lg:right-8 lg:left-auto lg:mx-0 lg:max-w-[400px] lg:px-0 lg:pb-6">
      {href ? (
        <Link href={href} className={cls}>
          {children}
        </Link>
      ) : (
        <button className={cls} onClick={onClick} disabled={disabled}>
          {children}
        </button>
      )}
    </div>
  );
}

/** Green split CTA: "1 item | ₹140" on the left, action on the right. */
export function SplitCta({
  left,
  sub,
  action,
  onClick,
  href,
  disabled,
  tone = "g",
}: {
  left: ReactNode;
  sub?: ReactNode;
  action: ReactNode;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  tone?: "o" | "g";
}) {
  const inner = (
    <>
      <div className="text-left">
        {left}
        {sub && <div className="text-[11px] font-medium">{sub}</div>}
      </div>
      <div className="self-center">{action}</div>
    </>
  );
  const cls = `flex w-full justify-between rounded-cta p-4 text-[15px] font-extrabold ${tone === "g" ? "btn-g" : "btn-o"}`;
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 mx-auto w-full max-w-[430px] px-3 pb-4 lg:right-8 lg:left-auto lg:mx-0 lg:max-w-[400px] lg:px-0 lg:pb-6">
      {href ? (
        <Link href={href} className={cls}>
          {inner}
        </Link>
      ) : (
        <button className={cls} onClick={onClick} disabled={disabled}>
          {inner}
        </button>
      )}
    </div>
  );
}

export function BottomNav({ active }: { active: "campus" | "account" }) {
  const item = (label: string, icon: ReactNode, href: string | null, on = false) => {
    const inner = (
      <>
        <span className={`flex py-[3px] ${on ? "rounded-xl bg-o/14 px-3.5" : ""}`}>{icon}</span>
        {label}
      </>
    );
    const cls = `flex flex-col items-center gap-[3px] text-[11px] ${on ? "font-extrabold text-o2" : `font-semibold text-mu ${href ? "hover:text-o2" : ""}`}`;
    return href ? (
      <Link key={label} href={href} className={cls}>
        {inner}
      </Link>
    ) : (
      <span key={label} className={`${cls} opacity-70`} title="Part of the Swiggy app">
        {inner}
      </span>
    );
  };
  return (
    <nav className="fixed inset-x-0 bottom-0 z-30 mx-auto flex w-full max-w-[430px] justify-around lg:hidden border-t border-line bg-white px-1 pt-2.5 pb-5 shadow-card">
      {item("Food", <Utensils size={20} />, null)}
      {item("Instamart", <ShoppingCart size={20} />, null)}
      {item("CampusLoop", <GraduationCap size={20} />, "/", active === "campus")}
      {item("Dineout", <CircleDot size={20} />, null)}
      {item("Account", <User size={20} />, "/account", active === "account")}
    </nav>
  );
}

export function Avatar({ name, i = 0, size = 32, overlap = false, color }: { name: string; i?: number; size?: number; overlap?: boolean; color?: string }) {
  return (
    <div
      className={`flex shrink-0 items-center justify-center rounded-full border-2 border-white font-extrabold text-white ${overlap ? "-ml-2" : ""}`}
      style={{ background: color || avColor(i), width: size, height: size, fontSize: size > 34 ? 15 : size < 30 ? 11 : 13 }}
    >
      {name.length > 2 ? initial(name) : name}
    </div>
  );
}

export function AvatarStack({ names, total }: { names: string[]; total: number }) {
  const shown = names.slice(0, 3);
  const extra = total - shown.length;
  return (
    <div className="flex items-center pl-2">
      {shown.map((n, i) => (
        <Avatar key={i} name={n} i={i} overlap />
      ))}
      {extra > 0 && <Avatar name={`+${extra}`} color="#5B6070" overlap />}
    </div>
  );
}

export function Bar({ pct, color = "var(--color-o)" }: { pct: number; color?: string }) {
  return (
    <div className="bar">
      <i style={{ width: `${Math.max(0, Math.min(100, pct))}%`, background: color }} />
    </div>
  );
}

export function Row({ label, value, strong, tone }: { label: ReactNode; value: ReactNode; strong?: boolean; tone?: "g" }) {
  return (
    <div className={`flex justify-between text-[13px] ${strong ? "font-extrabold" : ""}`}>
      <span className={strong ? "text-tx" : "text-mu"}>{label}</span>
      <span className={`${strong ? "font-extrabold" : "font-semibold"} ${tone === "g" ? "text-gd" : "text-tx"}`}>{value}</span>
    </div>
  );
}

export const Divider = () => <div className="h-px bg-line" />;

export function Veg({ veg }: { veg: boolean }) {
  return <span className={`veg ${veg ? "" : "nonveg"}`} aria-label={veg ? "Veg" : "Non-veg"} />;
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="card animate-pulse text-center text-sm font-semibold text-mu">
      {label}
    </div>
  );
}

export function ErrorCard({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error);
  const offline = msg.includes("Failed to fetch") || msg.includes("NetworkError");
  return (
    <div className="card border-r/30 bg-rtint text-sm font-semibold text-rd">
      {offline ? "Can't reach the CampusLoop server. If it's on a free plan it may be waking up; try again in a minute." : msg}
      {retry && (
        <button className="mt-2 block font-extrabold underline" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  );
}

/** Small toast for action errors and confirmations. */
export function useToast() {
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const show = (text: string, bad = false) => {
    setMsg({ text, bad });
    setTimeout(() => setMsg(null), 3500);
  };
  const node = msg ? (
    <div
      role="status"
      className={`fixed inset-x-0 top-4 z-50 mx-auto w-[calc(100%-24px)] max-w-[406px] rounded-2xl px-4 py-3 text-sm font-bold text-white shadow-card ${msg.bad ? "bg-rd" : "bg-tx"}`}
    >
      {msg.text}
    </div>
  ) : null;
  return { show, node, err: (e: unknown) => show(e instanceof Error ? e.message : String(e), true) };
}

export function EmptyCard({ icon, title, text, action }: { icon?: ReactNode; title: string; text?: ReactNode; action?: ReactNode }) {
  return (
    <div className="card flex flex-col items-center gap-2 py-6 text-center">
      {icon && <div className="ic">{icon}</div>}
      <div className="font-extrabold">{title}</div>
      {text && <div className="m">{text}</div>}
      {action}
    </div>
  );
}

/** Group reward tiers on one bar: free delivery, dessert, 10% off. */
export function TierBar({ total, tiers }: { total: number; tiers: { at: number; label: string; key: string }[] }) {
  const max = tiers[tiers.length - 1]?.at || 1;
  const icon: Record<string, string> = { free_delivery: "🛵", dessert: "🍨", discount: "🏷️" };
  return (
    <div>
      <div className="relative h-2.5 rounded bg-tx/8">
        <i className="absolute inset-y-0 left-0 rounded bg-o transition-[width] duration-500" style={{ width: `${Math.min(100, (total / max) * 100)}%` }} />
        {tiers.map((t) => (
          <span
            key={t.key}
            className={`absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white ${total >= t.at ? "bg-g" : "bg-off"}`}
            style={{ left: `${(t.at / max) * 100}%` }}
          />
        ))}
      </div>
      <div className="mt-2 grid grid-cols-3 gap-1.5 text-center">
        {tiers.map((t) => (
          <div key={t.key} className={`rounded-xl px-1.5 py-1.5 text-[11px] font-bold ${total >= t.at ? "bg-g/12 text-gd" : "bg-soft text-mu"}`}>
            <div className="text-sm">
              {icon[t.key]} ₹{Math.round(t.at / 100)}
            </div>
            {t.key === "free_delivery" ? "Free delivery" : t.key === "dessert" ? "Free dessert" : t.label.replace(" for everyone", "")}
          </div>
        ))}
      </div>
    </div>
  );
}

/** A sideways row with round arrows at the top right and a small orange scroll indicator, like swiggy.com. */
export function Scroller({ title, extra, children }: { title: ReactNode; extra?: ReactNode; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const [s, setS] = useState({ left: false, right: false, at: 0, size: 1 });
  const update = useCallback(() => {
    const e = ref.current;
    if (!e) return;
    const max = e.scrollWidth - e.clientWidth;
    setS({ left: e.scrollLeft > 4, right: e.scrollLeft < max - 4, at: max > 0 ? e.scrollLeft / max : 0, size: e.scrollWidth ? e.clientWidth / e.scrollWidth : 1 });
  }, []);
  useEffect(() => {
    update();
    window.addEventListener("resize", update);
    return () => window.removeEventListener("resize", update);
  }, [update, children]);
  const go = (dir: number) => ref.current?.scrollBy({ left: dir * ref.current.clientWidth * 0.8, behavior: "smooth" });
  return (
    <div className="wide min-w-0">
      <div className="mb-2.5 flex items-center justify-between gap-2 px-1">
        <span className="text-[17px] font-extrabold">{title}</span>
        <div className="flex items-center gap-2">
          {extra}
          <button aria-label="Scroll left" className="arrow-btn" disabled={!s.left} onClick={() => go(-1)}>
            <ArrowLeft size={16} />
          </button>
          <button aria-label="Scroll right" className="arrow-btn" disabled={!s.right} onClick={() => go(1)}>
            <ArrowRight size={16} />
          </button>
        </div>
      </div>
      <div ref={ref} onScroll={update} className="-mx-3 flex gap-3 overflow-x-auto scroll-smooth px-3 pt-1 pb-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {children}
      </div>
      {s.size < 0.99 && (
        <div className="mx-auto mt-1 h-1 w-14 overflow-hidden rounded bg-tx/10" aria-hidden>
          <i className="block h-1 rounded bg-o transition-[margin] duration-200" style={{ width: `${s.size * 100}%`, marginLeft: `${s.at * (1 - s.size) * 100}%` }} />
        </div>
      )}
    </div>
  );
}
