"use client";

import Link from "next/link";
import { ArrowRight, CircleDot, GraduationCap, Home as HomeIcon, MapPin, MessageCircleHeart, Mic, Search, ShoppingCart, Users, Utensils, Zap } from "lucide-react";
import { Body, ErrorCard, Screen, TierBar } from "@/components/ui";
import { clock, initial, mmss, rs } from "@/lib/api";
import { useApi, useCountdown } from "@/lib/hooks";
import { partyHref } from "@/lib/routes";
import type { Pool } from "@/lib/types";

type HomeData = {
  user: { id: string; name: string };
  location: { hostel: string; campus: string };
  cards: {
    party_split: { title: string; subtitle: string; active: { id: string; status: string; members: number } | null };
    hostel_window: {
      title: string;
      subtitle: string;
      live: boolean;
      seconds_left: number | null;
      window_id: string | null;
      joined: number;
      pool: Pool | null;
      next: { id: string; seconds_to_open: number | null } | null;
    };
    flash_deals: { title: string; subtitle: string; count: number; until: string | null };
  };
};

export default function HomePage() {
  const { data, error, mutate } = useApi<HomeData>("/home", { refreshInterval: 30000 });
  const c = data?.cards;
  const nextIn = useCountdown(c?.hostel_window.next?.seconds_to_open);

  return (
    <Screen nav="campus">
      <Body className="bg-[linear-gradient(#fff_0,#fff_250px,transparent_250px)] !pt-4 lg:bg-none">
        <div className="flex items-center gap-3">
          <MapPin size={20} className="text-o2" />
          <div className="flex-1">
            <div className="text-lg font-extrabold">{data?.location.hostel ?? "Your hostel"}</div>
            <div className="m">{data?.location.campus ?? "Campus"}</div>
          </div>
          <Link href="/account" className="card flex size-10 items-center justify-center !rounded-full !p-0 font-extrabold text-o2" aria-label="Account">
            {initial(data?.user.name)}
          </Link>
        </div>

        <Link href="/party/new" className="card flex items-center gap-2.5 !rounded-2xl !px-3.5 !py-3 text-mu">
          <Search size={20} />
          <span className="flex-1 text-sm">Start a party: &quot;Dinner for 4, ₹200 each&quot;</span>
          <Mic size={20} className="text-o2" />
        </Link>

        <PoolHero hw={c?.hostel_window} nextIn={nextIn} />

        <div className="flex gap-2 text-center text-[11px] font-semibold">
          {[
            ["Food", <Utensils key="f" size={24} />],
            ["Instamart", <ShoppingCart key="i" size={24} />],
          ].map(([l, ic]) => (
            <div key={l as string} className="card flex flex-1 flex-col items-center !px-1 !py-3 text-mu">
              {ic}
              <div className="text-tx">{l}</div>
            </div>
          ))}
          <div className="flex flex-1 flex-col items-center rounded-card bg-o px-1 py-3 font-extrabold text-white">
            <GraduationCap size={24} />
            <div>CampusLoop</div>
          </div>
          <div className="card flex flex-1 flex-col items-center !px-1 !py-3 text-mu">
            <CircleDot size={24} />
            <div className="text-tx">Dineout</div>
          </div>
        </div>

        <div className="card wide flex items-center gap-2 !rounded-3xl !p-[18px]">
          <div className="flex-1">
            <span className="pill pill-o">
              <GraduationCap size={12} strokeWidth={2.5} />
              ONLY FOR STUDENTS
            </span>
            <div className="my-1.5 text-[28px] font-extrabold text-o2">CampusLoop</div>
            <div className="text-[13px] font-semibold text-mu">Order together. Save together. Waste less food.</div>
          </div>
          <div className="text-[56px]">🍱</div>
        </div>

        <div className="wide mt-0.5 text-[17px] font-extrabold">More on CampusLoop</div>
        {error && <ErrorCard error={error} retry={() => mutate()} />}

        <FeatureCard
          href="/budieee/"
          icon={<MessageCircleHeart size={24} />}
          title="Budieee"
          sub="Your food friend. Tell it your mood, budget or diet"
          pill={<span className="pill pill-o">What should I eat?</span>}
        />
        <FeatureCard
          href={c?.party_split.active ? partyHref(c.party_split.active.id, c.party_split.active.status) : "/party/new"}
          icon={<Users size={24} />}
          title="Party Split"
          sub={c?.party_split.subtitle ?? "Order with friends, pay separately"}
          pill={
            c?.party_split.active ? (
              <span className="pill pill-o">{c.party_split.active.members} friends ordering</span>
            ) : (
              <span className="pill pill-o">Plan with Budieee</span>
            )
          }
        />
        <FeatureCard
          href="/deals/"
          icon={<Zap size={24} />}
          title="Late Night Flash Deals"
          sub={c?.flash_deals.subtitle ?? "Fresh food at 50% off, every night after 9 PM"}
          pill={
            c && c.flash_deals.count > 0 ? (
              <span className="pill pill-r">
                {c.flash_deals.count} deal{c.flash_deals.count > 1 ? "s" : ""} till {clock(c.flash_deals.until)}
              </span>
            ) : (
              <span className="pill pill-x">Deals go live after 9 PM</span>
            )
          }
        />
      </Body>
    </Screen>
  );
}

function PoolHero({ hw, nextIn }: { hw?: HomeData["cards"]["hostel_window"]; nextIn: number | null }) {
  const p = hw?.pool;
  const href = hw?.window_id ? `/windows/?id=${hw.window_id}` : hw?.next ? `/windows/?id=${hw.next.id}` : "/windows/";
  return (
    <Link href={href} className="card flex flex-col gap-2.5 !rounded-3xl !border-o/30 !p-[18px]">
      <div className="flex items-center gap-3">
        <div className="ic !bg-o !text-white">
          <HomeIcon size={24} />
        </div>
        <div className="flex-1">
          <div className="text-lg font-extrabold">Community Order</div>
          <div className="m">{hw?.subtitle ?? "Order with your hostel and skip the delivery fee"}</div>
        </div>
      </div>
      {p ? (
        <>
          <div className="flex items-baseline justify-between">
            <span className="text-2xl font-extrabold">
              {rs(p.group_total)} <span className="text-sm font-semibold text-mu">group order</span>
            </span>
            <span className="pill pill-r">● OPEN · {hw?.joined ?? 0} in</span>
          </div>
          <TierBar total={p.group_total} tiers={p.tiers} />
          {p.next_tier && (
            <div className="text-xs font-bold text-o2">
              {rs(p.next_tier.more)} more for {p.next_tier.key === "free_delivery" ? "free delivery" : p.next_tier.key === "dessert" ? "a free dessert" : "10% off for everyone"}
            </div>
          )}
        </>
      ) : hw?.next ? (
        <span className="pill pill-x self-start">🔒 Last order locked · next opens in {mmss(nextIn)}</span>
      ) : null}
      <span className="btn-o rounded-cta py-3 text-center text-sm font-extrabold">
        {p ? "Join & order" : hw?.next ? "See the next order" : "Start a Community Order"}
      </span>
    </Link>
  );
}

function FeatureCard({ href, icon, title, sub, pill }: { href: string; icon: React.ReactNode; title: string; sub: string; pill?: React.ReactNode }) {
  return (
    <Link href={href} className="card group flex items-center gap-3">
      <div className="ic">{icon}</div>
      <div className="flex-1">
        <div className="font-extrabold">{title}</div>
        <div className="m">{sub}</div>
        {pill && <div className="mt-1">{pill}</div>}
      </div>
      <span className="go-btn" aria-hidden>
        <ArrowRight size={17} />
      </span>
    </Link>
  );
}
