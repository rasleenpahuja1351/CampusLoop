"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Briefcase, Building2, CheckCircle2, ChevronRight, CreditCard, Heart, MapPin, Settings, ShoppingBag } from "lucide-react";
import { Screen, useToast } from "@/components/ui";
import { del, post, put } from "@/lib/api";
import { dishEmoji } from "@/lib/emoji";
import { useApi, useMe } from "@/lib/hooks";
import { payOrder, type PayOrder } from "@/lib/pay";

type Order = {
  id: string;
  restaurant: string;
  placed_at: string;
  delivered_at: string;
  status: "delivered" | "on_the_way";
  items: { name: string; qty: number }[];
  total: number;
};
type Tab = "orders" | "favourites" | "payments" | "addresses" | "settings";

const MENU: { id: Tab; label: string; icon: React.ReactNode }[] = [
  { id: "orders", label: "Orders", icon: <ShoppingBag size={18} /> },
  { id: "favourites", label: "Favourites", icon: <Heart size={18} /> },
  { id: "payments", label: "Payments", icon: <CreditCard size={18} /> },
  { id: "addresses", label: "Addresses", icon: <MapPin size={18} /> },
  { id: "settings", label: "Settings", icon: <Settings size={18} /> },
];

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { weekday: "short", month: "short", day: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: true, timeZone: "Asia/Kolkata" });

export default function AccountPage() {
  return (
    <Suspense>
      <Account />
    </Suspense>
  );
}

function Account() {
  const { data: me, mutate: mutateMe } = useMe();
  const { data: hist } = useApi<{ orders: Order[]; favourites: string[] }>("/me/orders?limit=10");
  // the open tab lives in the address (?tab=…), so the sidebar menu and the back button both work
  const router = useRouter();
  const asked = useSearchParams().get("tab");
  const tab: Tab = MENU.find((m) => m.id === asked)?.id ?? "orders";
  const setTab = (t: Tab) => router.replace(`/account/?tab=${t}`, { scroll: false });
  const [editing, setEditing] = useState(false);
  const toast = useToast();
  const dues = me ? Math.round(me.dues / 100) : 0;

  return (
    <Screen nav="account">
      {toast.node}
      <section className="bg-[#37718e] px-5 pt-6 pb-16 text-white lg:px-10 lg:pt-10 lg:pb-24">
        <div className="text-[11px] font-extrabold tracking-wide text-white/70">MY ACCOUNT</div>
        <div className="mt-2 flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-2xl font-extrabold lg:text-[34px]">{me?.name ?? "…"}</h1>
            <div className="mt-1 text-sm font-semibold text-white/85">
              {me?.hostel?.name ?? "No hostel yet"} · {me?.diet.veg ? "Veg" : "Non-veg"} · ₹{me?.budget_band ?? "…"} a meal
            </div>
          </div>
          <button
            className="border border-white/80 px-4 py-2 text-xs font-extrabold tracking-wide hover:bg-white/10"
            onClick={() => {
              setTab("settings");
              setEditing(true);
            }}
          >
            EDIT PROFILE
          </button>
        </div>
      </section>

      <div className="relative -mt-10 bg-white px-3 py-4 shadow-card lg:mx-6 lg:-mt-14 lg:grid lg:grid-cols-[230px_1fr] lg:gap-8 lg:p-8">
        <nav className="-mx-3 flex gap-1 overflow-x-auto px-3 pb-3 lg:mx-0 lg:flex-col lg:gap-0 lg:self-start lg:bg-[#edf1f7] lg:p-3">
          {MENU.map((m) => (
            <button
              key={m.id}
              onClick={() => setTab(m.id)}
              className={`flex shrink-0 items-center gap-3 rounded-full px-3.5 py-2 text-sm font-bold lg:rounded-none lg:px-5 lg:py-4 lg:text-[15px] ${
                tab === m.id ? "bg-tx text-white lg:bg-white lg:text-tx" : "bg-soft text-mu lg:bg-transparent lg:text-tx"
              }`}
            >
              <span className={`flex size-7 items-center justify-center rounded-full ${tab === m.id ? "lg:bg-tx lg:text-white" : "lg:bg-mu lg:text-white"}`}>{m.icon}</span>
              {m.label}
              {m.id === "payments" && dues > 0 && <span className="size-2 rounded-full bg-r" aria-label="Dues pending" />}
            </button>
          ))}
        </nav>

        <div key={tab} className="min-w-0 animate-[rise_.3s_ease_both] pt-1">
          {tab === "orders" && <Orders orders={hist?.orders} hostel={me?.hostel?.name} />}
          {tab === "favourites" && <Favourites names={hist?.favourites} />}
          {tab === "payments" && <Payments dues={dues} toast={toast} onPaid={() => mutateMe()} />}
          {tab === "addresses" && <Addresses toast={toast} />}
          {tab === "settings" && <SettingsTab editing={editing} setEditing={setEditing} toast={toast} />}
        </div>
      </div>
    </Screen>
  );
}

function Title({ children }: { children: React.ReactNode }) {
  return <h2 className="mb-4 text-xl font-extrabold lg:text-2xl">{children}</h2>;
}

function Orders({ orders, hostel }: { orders?: Order[]; hostel?: string }) {
  if (!orders) return <div className="m">Loading your orders…</div>;
  return (
    <>
      <Title>Past Orders</Title>
      {orders.length === 0 && <div className="m">No orders yet. Your Community Orders, Party Splits and Flash Deals will show here.</div>}
      <div className="flex flex-col gap-4">
        {orders.map((o) => (
          <article key={o.id} className="border border-line p-4 lg:p-6">
            <div className="flex gap-4">
              <div className="flex size-16 shrink-0 items-center justify-center bg-otint text-3xl lg:size-24 lg:text-5xl">{dishEmoji(o.items[0]?.name ?? "")}</div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-col gap-1 xl:flex-row xl:items-start xl:justify-between">
                  <div className="text-base font-extrabold lg:text-lg">{o.restaurant}</div>
                  <div className="flex items-center gap-1.5 text-xs font-semibold text-mu lg:text-sm">
                    {o.status === "delivered" ? (
                      <>
                        Delivered on {when(o.delivered_at)} <CheckCircle2 size={18} className="shrink-0 fill-g text-white" />
                      </>
                    ) : (
                      <span className="font-bold text-o2">On the way</span>
                    )}
                  </div>
                </div>
                <div className="mt-0.5 text-xs text-mu">{hostel}</div>
                <div className="mt-1 text-xs text-mu">
                  ORDER #{o.id} | {when(o.placed_at)}
                </div>
              </div>
            </div>
            <div className="my-4 border-t border-dashed border-line" />
            <div className="flex flex-col gap-1 text-sm lg:flex-row lg:justify-between">
              <div>{o.items.map((i) => `${i.name} x ${i.qty}`).join(", ")}</div>
              <div className="shrink-0 font-semibold">Total Paid: ₹{Math.round(o.total / 100)}</div>
            </div>
            <Link href="/windows/" className="mt-4 inline-block border border-o px-6 py-2.5 text-xs font-extrabold tracking-wide text-o2 hover:bg-otint">
              REORDER WITH YOUR HOSTEL
            </Link>
          </article>
        ))}
      </div>
    </>
  );
}

function Favourites({ names }: { names?: string[] }) {
  if (!names) return <div className="m">Loading…</div>;
  return (
    <>
      <Title>Favourites</Title>
      <div className="m mb-3">The dishes you order most.</div>
      <div className="grid gap-3 sm:grid-cols-2">
        {names.map((n) => (
          <Link key={n} href="/windows/" className="card flex items-center gap-3">
            <div className="th">{dishEmoji(n)}</div>
            <div className="flex-1 font-extrabold">{n}</div>
            <ChevronRight size={18} className="text-mu" />
          </Link>
        ))}
        {names.length === 0 && <div className="m">Order a few times and your favourites will show here.</div>}
      </div>
    </>
  );
}

type Toast = ReturnType<typeof useToast>;

function Payments({ dues, toast, onPaid }: { dues: number; toast: Toast; onPaid: () => void }) {
  const [busy, setBusy] = useState(false);
  const pay = async () => {
    setBusy(true);
    try {
      const r = await post<{ payment: PayOrder | null }>("/me/dues/pay");
      if (r.payment) await payOrder(r.payment, "Clear CampusLoop dues");
      toast.show("Dues cleared");
      onPaid();
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Title>Payments</Title>
      {dues > 0 ? (
        <div className="card mb-3 flex flex-col gap-2 !border-r/30 bg-rtint">
          <div className="text-base font-extrabold text-rd">₹{dues} pending dues</div>
          <div className="m">From a cash-on-delivery order that was cancelled or refused. Clear it to place your next order.</div>
          <button className="btn-o self-start rounded-cta px-4 py-2.5 text-sm font-extrabold" disabled={busy} onClick={pay}>
            Pay ₹{dues} now
          </button>
        </div>
      ) : (
        <div className="card mb-3 flex items-center gap-2 font-bold text-gd">
          <CheckCircle2 size={18} /> No pending dues
        </div>
      )}
      <div className="card flex flex-col gap-1">
        <div className="font-extrabold">How you pay</div>
        <div className="m">Choose UPI or cash on delivery at checkout. Cash on delivery can&apos;t be cancelled, and a refused order becomes dues. Payments run in test mode in this demo, so no real money moves.</div>
      </div>
    </>
  );
}

function Addresses({ toast }: { toast: Toast }) {
  const { data, mutate } = useApi<Prefs>("/me/settings");
  const [edit, setEdit] = useState<Partial<Address> | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!edit?.label?.trim() || !edit.line?.trim()) return toast.show("Add a name and the address");
    setBusy(true);
    try {
      const body = { label: edit.label.trim(), line: edit.line.trim(), kind: edit.kind ?? "other" };
      const r = edit.id ? await put<{ addresses: Address[] }>(`/me/addresses/${edit.id}`, body) : await post<{ addresses: Address[] }>("/me/addresses", body);
      await mutate(data && { ...data, addresses: r.addresses }, { revalidate: false });
      setEdit(null);
      toast.show("Address saved");
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  const remove = async (a: Address) => {
    if (!window.confirm(`Delete the address "${a.label}"?`)) return;
    try {
      const r = await del<{ addresses: Address[] }>(`/me/addresses/${a.id}`);
      await mutate(data && { ...data, addresses: r.addresses }, { revalidate: false });
      toast.show("Address deleted");
    } catch (e) {
      toast.err(e);
    }
  };

  if (!data) return <div className="m">Loading…</div>;
  return (
    <>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h2 className="text-xl font-extrabold lg:text-2xl">Manage Addresses</h2>
        <button className="text-sm font-extrabold text-o2 hover:text-o3" onClick={() => setEdit({ kind: "other", label: "", line: "" })}>
          + ADD NEW
        </button>
      </div>
      {edit && (
        <form
          className="mb-4 flex flex-col gap-3 border border-o/40 bg-otint/40 p-5"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          <div className="font-extrabold">{edit.id ? "Edit address" : "New address"}</div>
          <input
            value={edit.label ?? ""}
            onChange={(e) => setEdit({ ...edit, label: e.target.value })}
            placeholder="Name, e.g. Hostel or Library"
            maxLength={40}
            className="rounded-xl border border-line bg-white px-3 py-2 text-sm outline-none focus:border-o"
          />
          <textarea
            value={edit.line ?? ""}
            onChange={(e) => setEdit({ ...edit, line: e.target.value })}
            placeholder="Room, building, campus"
            maxLength={240}
            rows={2}
            className="rounded-xl border border-line bg-white px-3 py-2 text-sm outline-none focus:border-o"
          />
          <div className="flex gap-2">
            {(["hostel", "work", "other"] as const).map((k) => (
              <button type="button" key={k} onClick={() => setEdit({ ...edit, kind: k })} className={`pill capitalize ${edit.kind === k ? "pill-o" : "pill-x"}`}>
                {k}
              </button>
            ))}
          </div>
          <div className="flex gap-2">
            <button className="btn-o rounded-cta px-4 py-2 text-sm font-extrabold" disabled={busy}>
              Save address
            </button>
            <button type="button" className="px-3 text-sm font-bold text-mu" onClick={() => setEdit(null)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        {data.addresses.map((a) => (
          <div key={a.id} className="flex gap-4 border border-line p-5">
            <span className="mt-0.5 shrink-0 text-tx">{a.kind === "work" ? <Briefcase size={22} /> : a.kind === "hostel" ? <Building2 size={22} /> : <MapPin size={22} />}</span>
            <div className="min-w-0">
              <div className="text-base font-extrabold">{a.label}</div>
              <div className="mt-1 text-sm leading-relaxed text-mu">{a.line}</div>
              <div className="mt-3 flex gap-5 text-sm font-extrabold text-o2">
                <button className="hover:text-o3" onClick={() => setEdit(a)}>
                  EDIT
                </button>
                <button className="hover:text-o3" onClick={() => remove(a)}>
                  DELETE
                </button>
              </div>
            </div>
          </div>
        ))}
        {data.addresses.length === 0 && <div className="m">No saved addresses. Add one to get Community Orders delivered there.</div>}
      </div>
    </>
  );
}

function Toggle({ on, onChange, label }: { on: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <button
      role="switch"
      aria-checked={on}
      aria-label={label}
      onClick={() => onChange(!on)}
      className={`relative h-7 w-12 shrink-0 rounded-full ${on ? "bg-o" : "bg-off"}`}
    >
      <span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] duration-200 ${on ? "left-6" : "left-1"}`} />
    </button>
  );
}

type Prefs = { sms_reminders: boolean; addresses: Address[] };
type Address = { id: string; kind: "hostel" | "work" | "other"; label: string; line: string };

function SettingsTab({ editing, setEditing, toast }: { editing: boolean; setEditing: (v: boolean) => void; toast: Toast }) {
  const { data: me, mutate: mutateMe } = useMe();
  const { data: prefs, mutate: mutatePrefs } = useApi<Prefs>("/me/settings");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState<{ is_veg: boolean; spice_level: number; budget_band: number } | null>(null);
  const f = form ?? (me ? { is_veg: me.diet.veg, spice_level: me.spice_level, budget_band: me.budget_band } : null);

  const setSms = async (v: boolean) => {
    try {
      await mutatePrefs(post<Prefs>("/me/settings", { sms_reminders: v }), { optimisticData: prefs && { ...prefs, sms_reminders: v } });
      toast.show(v ? "Reminders on" : "Reminders off");
    } catch (e) {
      toast.err(e);
    }
  };

  const save = async () => {
    if (!f) return;
    setBusy(true);
    try {
      await post("/onboarding/answers", f);
      await mutateMe();
      setForm(null);
      setEditing(false);
      toast.show("Profile saved");
    } catch (e) {
      toast.err(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Title>SMS Preferences</Title>
      <div className="flex flex-col gap-4">
        <div className="border border-line px-5 py-4 text-sm text-mu">Order related SMS cannot be turned off, because you need them to get your order.</div>
        <div className="flex flex-col gap-4 border border-line px-5 py-5 sm:flex-row sm:items-center">
          <div className="flex items-center justify-between gap-6 sm:w-80 sm:shrink-0">
            <span className="text-[15px] font-extrabold">Recommendations &amp; Reminders</span>
            {prefs ? <Toggle on={prefs.sms_reminders} onChange={setSms} label="Recommendations and reminders" /> : <span className="m">…</span>}
          </div>
          <div className="text-sm text-mu sm:border-l sm:border-line sm:pl-6">
            Keep this on to get Community Order, Flash Deal and Budieee suggestions, and reminders when your hostel&apos;s order is close to a reward.
          </div>
        </div>

        <h2 className="mt-4 text-xl font-extrabold lg:text-2xl">Profile</h2>
        <div className="flex flex-col gap-3 border border-line px-5 py-5">
          {f && !editing && (
            <div className="flex items-center justify-between gap-3">
              <div className="text-sm">
                {f.is_veg ? "Veg" : "Non-veg"} · {["Mild", "Medium", "Hot"][f.spice_level]} spice · ₹{f.budget_band} a meal
              </div>
              <button className="text-sm font-extrabold text-o2 hover:text-o3" onClick={() => setEditing(true)}>
                EDIT
              </button>
            </div>
          )}
          {f && editing && (
            <form
              className="flex flex-col gap-3"
              onSubmit={(e) => {
                e.preventDefault();
                save();
              }}
            >
              <label className="flex items-center justify-between text-sm font-bold">
                Vegetarian
                <Toggle on={f.is_veg} onChange={(v) => setForm({ ...f, is_veg: v })} label="Vegetarian" />
              </label>
              <div className="flex flex-col gap-1.5 text-sm font-bold">
                Spice
                <div className="flex gap-2">
                  {["Mild", "Medium", "Hot"].map((sp, i) => (
                    <button type="button" key={sp} onClick={() => setForm({ ...f, spice_level: i })} className={`pill ${f.spice_level === i ? "pill-o" : "pill-x"}`}>
                      {sp}
                    </button>
                  ))}
                </div>
              </div>
              <label className="flex flex-col gap-1.5 text-sm font-bold">
                Budget per meal (₹)
                <input
                  type="number"
                  min={50}
                  max={2000}
                  value={f.budget_band}
                  onChange={(e) => setForm({ ...f, budget_band: Number(e.target.value) })}
                  className="max-w-48 rounded-xl border border-line px-3 py-2 font-semibold outline-none focus:border-o"
                />
              </label>
              <div className="flex gap-2">
                <button className="btn-o rounded-cta px-4 py-2 text-sm font-extrabold" disabled={busy}>
                  Save
                </button>
                <button type="button" className="px-3 text-sm font-bold text-mu" onClick={() => { setForm(null); setEditing(false); }}>
                  Cancel
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </>
  );
}
