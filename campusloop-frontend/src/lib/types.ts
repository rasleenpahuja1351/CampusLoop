export type Chip = { key: string; label: string };

export type Candidate = {
  id: string;
  name: string;
  rating: number;
  eta_min: number;
  emoji: string;
  best_match: boolean;
  distance_km: number;
  reason: string;
  detail: string;
  fit_reason?: string;
  at_risk?: string[];
};

export type Item = {
  dish_id: string;
  name: string;
  price: number; // paise
  original_price: number;
  qty: number;
  deal_id: string | null;
  is_veg: boolean;
};

export type Member = {
  user_id: string;
  name: string;
  is_host: boolean;
  dropped: boolean;
  status: string;
  items: Item[];
  paid: boolean;
  joined_at: string;
};

export type Pick = {
  slot: "favourite" | "similar" | "budget" | "new" | "deal";
  dish_id: string;
  name: string;
  price: number; // rupees
  deal_price: number | null; // rupees
  deal_id: string | null;
  is_veg: boolean;
  reason: string;
};

export type Pack = {
  restaurant: string;
  size: number;
  price: number;
  original_price: number;
  discount_pct: number;
  title: string;
  summary: string;
  items: { name: string; qty: number; unit_price: number; is_veg: boolean; deal_id: string }[];
  group_first_until: string;
  each: number;
  reserved?: boolean;
  reserved_at?: string;
};

export type Party = {
  id: string;
  status: "planning" | "inviting" | "picking" | "paying" | "ordered";
  host: { id: string; name: string };
  raw_request: string;
  constraints: { size: number; budget_per_head: number | null; budget_total: number | null; veg_count: number };
  chips: Chip[];
  candidates: Candidate[];
  restaurant: { id: string; name: string; emoji: string; closes_at: string } | null;
  share: { share_code: string; url: string; whatsapp: string; display: string } | null;
  lock_at: string | null;
  seconds_to_lock: number | null;
  members: Member[];
  joined_count: number;
  size: number;
  my_picks: Pick[] | null;
  my_items: Item[] | null;
  my_budget: number | null;
  pack: Pack | null;
  order: unknown;
  agent_log: { role: "agent" | "user"; name?: string; text: string; at: string }[];
  live_deals: { deal_id: string; dish_id: string; price: number }[];
};

export type BillRow = {
  user_id: string;
  name: string;
  is_host: boolean;
  items: Item[];
  food: number;
  shared: number;
  total: number;
  paid: boolean;
  picked: boolean;
  auto_picked: boolean;
};

export type Bill = {
  party_id: string;
  restaurant: string;
  rows: BillRow[];
  food_total: number;
  fees: { delivery: number; taxes_and_charges: number; total: number };
  fees_each: number;
  group_total: number;
  paid_count: number;
  member_count: number;
  pack: Pack | null;
  each_without_deal: number | null;
  carts_needed: number;
};

export type Deal = {
  id: string;
  status: string;
  restaurant: { id: string; name: string; emoji: string };
  dish: { id: string; name: string; is_veg: boolean };
  price: number;
  original_price: number;
  discount_pct: number;
  qty_total: number;
  qty_left: number;
  sold: number;
  distance_km: number | null;
  times: { live_at: string; last_order_at: string; pickup_at: string; group_first_until: string };
  seconds_to_last_order: number;
  group_first_access: boolean;
  timeline: { label: string; at: string }[];
  alert_text?: string;
  predicted_qty?: number;
  range?: [number, number];
  quote?: Quote;
};

export type Quote = {
  deal_id: string;
  qty: number;
  unit_price: number;
  item_total: number;
  delivery: number;
  taxes_and_charges: number;
  to_pay: number;
  you_save: number;
  window: { id: string; joined: number } | null;
};

export type Win = {
  id: string;
  zone: { id: string; name: string; pickup: string };
  status: string;
  opens_at: string;
  closes_at: string;
  label: string;
  seconds_left: number | null;
  seconds_to_open: number | null;
  joined_count: number;
  fee_per_person: number;
  base_fee: number;
  tiers: { from: number; to: number | null; fee: number }[];
  next_tier: { more_needed: number; fee: number } | null;
  avatars: string[];
  joined_by_me: boolean;
  pool?: Pool;
  deal?: {
    deal_id: string;
    discount: number;
    max_discount: number;
    steps: { joined: number; discount: number }[];
    next_step: { more_needed: number; discount: number } | null;
    deals: { deal_id: string; dish: string; restaurant: string; price: number; original_price: number; qty_left: number }[];
    restaurant: string;
  };
  leaderboard?: { hostel: string; kg: number }[];
  next_window?: Win;
  top_suggestion?: { label: string; votes: number };
};

export type PoolTier = { at: number; key: "free_delivery" | "dessert" | "discount"; label: string; reached?: boolean };
export type Pool = {
  group_total: number;
  target: number;
  remaining: number;
  max: number;
  tiers: PoolTier[];
  next_tier: (PoolTier & { more: number }) | null;
  can_place: boolean;
  locked: boolean;
  rewards: {
    group_total: number;
    free_delivery: boolean;
    dessert: { user_id: string; name: string; order_total: number } | null;
    discount: { pct: number; savings: Record<string, number> } | null;
  } | null;
  cooldown_minutes: number;
};
