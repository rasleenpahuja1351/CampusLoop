"""Serving-time recommender: SASRec scores + the 4-slot re-ranker, group fit and deal matching.

Works with dishes we know (synthetic or recorded menus) and with unseen Swiggy
items: an unknown dish is scored through its side features (restaurant, price
band, veg), so a live MCP menu never breaks the picks.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

from ml.paths import ARTIFACTS, DATA
from ml.sasrec.model import SASRec
from ml.sasrec.train import pad_left, price_band, tod_bucket

SLOTS = ("favourite", "similar", "budget", "new")
COLD_START_MIN_ORDERS = 5
NON_MAIN = {"drink", "side", "bread", "dessert", "snack"}  # never offered as someone's meal pick


@dataclass
class Dish:
    id: str
    name: str
    price: float
    is_veg: bool
    restaurant_id: str | None = None
    tags: list[str] = field(default_factory=list)
    is_jain: bool = False
    swiggy_item_id: str | None = None
    deal_price: float | None = None
    deal_id: str | None = None

    @classmethod
    def from_any(cls, d: dict[str, Any]) -> "Dish":
        tags = d.get("tags") or []
        if isinstance(tags, str):
            tags = [t for t in tags.split("|") if t]
        return cls(id=str(d.get("id") or d.get("dish_id")), name=d.get("name", "?"), price=float(d.get("price", 0)),
                   is_veg=bool(d.get("is_veg", d.get("isVeg", False))), restaurant_id=d.get("restaurant_id"),
                   tags=list(tags), is_jain=bool(d.get("is_jain", "jain" in tags)),
                   swiggy_item_id=d.get("swiggy_item_id"), deal_price=d.get("deal_price"), deal_id=d.get("deal_id"))

    @property
    def is_main(self) -> bool:
        return not set(self.tags) & NON_MAIN

    @property
    def effective_price(self) -> float:
        return float(self.deal_price) if self.deal_price is not None else self.price

    def cuisine(self) -> str | None:
        known = {"north_indian", "rolls", "momos", "chinese", "south_indian", "pizza", "burgers", "night_canteen", "healthy"}
        for t in self.tags:
            if t in known:
                return t
        return self.tags[0] if self.tags else None


def _sigmoid(x):
    return 1 / (1 + math.exp(-x))


class Recommender:
    def __init__(self, artifacts: Path = ARTIFACTS, data: Path = DATA):
        ck = torch.load(artifacts / "sasrec.pt", map_location="cpu", weights_only=False)
        cfg = ck["config"]
        self.model = SASRec(cfg["n_items"], cfg["n_restaurants"], max_len=cfg["max_len"], d=cfg["d"])
        self.model.load_state_dict(ck["state_dict"])
        self.model.eval()
        self.L = cfg["max_len"]
        vocab = json.loads((artifacts / "sasrec_vocab.json").read_text())
        self.idx = {d: i + 1 for i, d in enumerate(vocab["dish_ids"])}
        self.rest_idx = {r: i + 1 for i, r in enumerate(vocab["rest_ids"])}
        self.dishes = pd.read_csv(data / "dishes.csv")
        self.dish_by_id = {r.id: r for r in self.dishes.itertuples()}
        self.by_swiggy = {str(r.swiggy_item_id): r.id for r in self.dishes.itertuples()}
        with torch.no_grad():
            allv = self.model.item_repr(torch.arange(cfg["n_items"] + 1))
            self.item_vecs = torch.nn.functional.normalize(allv, dim=-1).numpy()
        self._load_popularity(data)

    # ------------------------------------------------------------------ data
    def _load_popularity(self, data: Path):
        try:
            o = pd.read_csv(data / "orders.csv", usecols=["dish_id", "hostel_id", "ordered_at"])
            o["ordered_at"] = pd.to_datetime(o.ordered_at)
            recent = o[o.ordered_at >= o.ordered_at.max() - pd.Timedelta(days=14)]
            self.pop_global = recent.dish_id.value_counts().to_dict()
            self.pop_hostel = {h: g.dish_id.value_counts().to_dict() for h, g in recent.groupby("hostel_id")}
        except FileNotFoundError:
            self.pop_global, self.pop_hostel = {}, {}

    def resolve(self, dish: Dish) -> int:
        """Vocab index for a dish, or 0 when unknown (then side features carry the score)."""
        if dish.id in self.idx:
            return self.idx[dish.id]
        if dish.swiggy_item_id and str(dish.swiggy_item_id) in self.by_swiggy:
            return self.idx.get(self.by_swiggy[str(dish.swiggy_item_id)], 0)
        return 0

    def _item_vec_unknown(self, dish: Dish) -> torch.Tensor:
        m = self.model
        rest = torch.tensor([self.rest_idx.get(dish.restaurant_id or "", 0)])
        return (0.5 * m.rest_emb(rest) + 0.5 * m.price_emb(torch.tensor([price_band(dish.price)]))
                + 0.5 * m.veg_emb(torch.tensor([1 + int(dish.is_veg)])))[0]

    # --------------------------------------------------------------- scoring
    def history_items(self, history: list[str]) -> list[int]:
        return [self.idx[h] for h in history if h in self.idx]

    @torch.no_grad()
    def score_dishes(self, history: list[str], dishes: list[Dish], hour: int = 21) -> np.ndarray:
        items = self.history_items(history)
        if not items:
            return np.zeros(len(dishes))
        seq = torch.tensor(pad_left(np.array(items), self.L)).unsqueeze(0)
        tod = torch.zeros_like(seq)
        tod[0, -len(items[-self.L:]):] = tod_bucket(hour)
        u = self.model.user_vector(seq, tod)[0]
        out = []
        for d in dishes:
            ix = self.resolve(d)
            v = self.model.item_repr(torch.tensor([ix]))[0] if ix else self._item_vec_unknown(d)
            out.append(float(u @ v))
        return np.array(out)

    def popularity_scores(self, dishes: list[Dish], hostel_id: str | None, taste: dict | None) -> np.ndarray:
        pop = self.pop_hostel.get(hostel_id, self.pop_global) if hostel_id else self.pop_global
        mx = max(pop.values()) if pop else 1
        taste = taste or {}
        out = []
        for d in dishes:
            key = d.id if d.id in self.idx else self.by_swiggy.get(str(d.swiggy_item_id), d.id)
            s = pop.get(key, 0) / mx
            spice = taste.get("spice_level")
            if spice is not None and "spicy" in d.tags:
                s += 0.15 * (spice - 1)
            if taste.get("cuisines") and d.cuisine() in taste["cuisines"]:
                s += 0.2
            out.append(s)
        return np.array(out)

    def blended_scores(self, history, dishes, hostel_id=None, taste=None, hour=21) -> tuple[np.ndarray, str]:
        """Cold start blends popularity + taste answers, moving to SASRec as history grows."""
        n = len(self.history_items(history))
        pop = self.popularity_scores(dishes, hostel_id, taste)
        if n == 0:
            return pop * 4 - 2, "cold_start"
        sas = self.score_dishes(history, dishes, hour)
        w = min(1.0, n / COLD_START_MIN_ORDERS)
        z = (sas - sas.mean()) / (sas.std() + 1e-6)
        zp = (pop - pop.mean()) / (pop.std() + 1e-6)
        return w * z + (1 - w) * zp, ("sasrec" if w >= 1 else "blend")

    # ------------------------------------------------------------ the 4 picks
    @staticmethod
    def diet_ok(d: Dish, diet: dict) -> bool:
        if diet.get("veg") and not d.is_veg:
            return False
        if diet.get("jain") and not d.is_jain:
            return False
        if diet.get("no_egg") and "egg" in d.tags:
            return False
        for allergen in diet.get("allergens", []):
            if allergen in d.tags or allergen.lower() in d.name.lower():
                return False
        return True

    def picks(self, history: list[str], menu: list[dict], budget: float, diet: dict | None = None,
              deal_dishes: list[dict] | None = None, hostel_id: str | None = None, taste: dict | None = None,
              hour: int = 21, k: int = 4) -> dict:
        diet = diet or {}
        dishes = [Dish.from_any(m) for m in menu]
        deals = [Dish.from_any(m) for m in (deal_dishes or [])]
        allowed = [d for d in dishes if self.diet_ok(d, diet) and d.effective_price <= budget]
        allowed = [d for d in allowed if d.is_main] or allowed
        if not allowed:
            return {"picks": [], "mode": "none", "reason": "No dish fits this budget and diet"}
        scores, mode = self.blended_scores(history, allowed + deals, hostel_id, taste, hour)
        s_main, s_deal = scores[:len(allowed)], scores[len(allowed):]
        hist_counts = Counter(history)
        hist_names = Counter(self.dish_by_id[h].name for h in history if h in self.dish_by_id)
        tried_cuisines = {self.dish_by_id[h].cuisine for h in history if h in self.dish_by_id}
        fav_vecs = [self.item_vecs[self.idx[h]] for h, _ in hist_counts.most_common(5) if h in self.idx]
        fav_dish = next((self.dish_by_id[h] for h, _ in hist_counts.most_common(1) if h in self.dish_by_id), None)
        used: set[str] = set()
        out = []

        def sim_to_favs(d: Dish) -> float:
            ix = self.resolve(d)
            if not ix or not fav_vecs:
                return 0.0
            return float(max(self.item_vecs[ix] @ v for v in fav_vecs))

        def times_ordered(d: Dish) -> int:
            return hist_counts.get(d.id, 0) or hist_names.get(d.name, 0)

        def take(slot, cands, reason_fn):
            cands = [(s, d) for s, d in cands if d.id not in used]
            if not cands:
                return
            s, d = max(cands, key=lambda x: x[0])
            used.add(d.id)
            out.append({"slot": slot, "dish_id": d.id, "name": d.name, "price": d.price,
                        "deal_price": d.deal_price, "deal_id": d.deal_id, "is_veg": d.is_veg,
                        "score": round(_sigmoid(float(s)), 4), "reason": reason_fn(d)})

        pairs = list(zip(s_main, allowed))
        # 1. usual favourite: best score among dishes ordered before (by id or by name)
        before = [(s + 0.5 * times_ordered(d), d) for s, d in pairs if times_ordered(d) > 0]
        if before:
            take("favourite", before, lambda d: f"You've ordered this {times_ordered(d)} time{'s' if times_ordered(d) != 1 else ''}")
        else:
            close = [(s + 2 * sim_to_favs(d), d) for s, d in pairs]
            take("favourite", close, lambda d: "Closest to what you usually order" if fav_vecs else "Popular in your hostel")
        # 2. similar: high score, not ordered before, embedding similarity > 0.7 (falls back to most similar)
        new_items = [(s, d) for s, d in pairs if times_ordered(d) == 0]
        sim = [(s, d) for s, d in new_items if sim_to_favs(d) > 0.7] or [(s + sim_to_favs(d), d) for s, d in new_items]
        fav_name = fav_dish.name if fav_dish is not None else None
        take("similar", sim, lambda d: f"Fans of your {fav_name} love this" if fav_name else "Rated highly by students like you")
        # 3. budget: best score at or under 70% of budget
        usual_price = float(np.median([self.dish_by_id[h].price for h in history if h in self.dish_by_id])) if history else budget
        cheap = [(s, d) for s, d in pairs if d.effective_price <= 0.7 * budget]
        take("budget", cheap, lambda d: f"Saves you ₹{max(0, int(usual_price - d.effective_price))} vs your usual"
             if usual_price > d.effective_price else f"Only ₹{int(d.effective_price)}")
        # 4. try something new: untried cuisine/tag, with a diversity bonus
        novel = [(s + (0.8 if d.cuisine() not in tried_cuisines else 0.0) - 0.3 * sim_to_favs(d), d)
                 for s, d in pairs if times_ordered(d) == 0]
        take("new", novel, lambda d: f"New for you: {(d.cuisine() or 'something different').replace('_', ' ').title()}")
        # Party Pack rule: a deal dish replaces one slot if its taste score is in the user's top 20%
        if deals:
            thresh = float(np.quantile(s_main, 0.8)) if len(s_main) else 0.0
            best = max(zip(s_deal, deals), key=lambda x: x[0])
            if best[0] >= thresh and self.diet_ok(best[1], diet) and best[1].effective_price <= budget:
                d = best[1]
                slot_to_drop = "similar" if any(p["slot"] == "similar" for p in out) else out[-1]["slot"]
                out = [p for p in out if p["slot"] != slot_to_drop]
                out.insert(1, {"slot": "deal", "dish_id": d.id, "name": d.name, "price": d.price,
                               "deal_price": d.deal_price, "deal_id": d.deal_id, "is_veg": d.is_veg,
                               "score": round(_sigmoid(float(best[0])), 4),
                               "reason": f"Flash deal that matches your taste: ₹{int(d.effective_price)} (was ₹{int(d.price)})"})
        return {"picks": out[:k], "mode": mode, "history_len": len(self.history_items(history))}

    # ----------------------------------------------------------- group fit
    def group_fit(self, members: list[dict], restaurants: list[dict], floor: float = 0.05) -> list[dict]:
        """members: [{user_id, name, history, budget, diet}], restaurants: [{id, name, menu: [...]}].
        Group score = 0.6 * min + 0.4 * mean of each member's best affordable, diet-safe dish."""
        results = []
        for r in restaurants:
            menu = [Dish.from_any(m) for m in r.get("menu", [])]
            per_member, excluded = [], False
            for m in members:
                ok = [d for d in menu if self.diet_ok(d, m.get("diet", {})) and d.effective_price <= m.get("budget", 1e9)]
                ok = [d for d in ok if d.is_main] or ok
                if not ok:
                    excluded = True
                    per_member.append({"user_id": m.get("user_id"), "name": m.get("name"), "best": None, "score": 0.0})
                    continue
                sc, _ = self.blended_scores(m.get("history", []), ok, m.get("hostel_id"), m.get("taste"))
                j = int(np.argmax(sc))
                per_member.append({"user_id": m.get("user_id"), "name": m.get("name"), "best": ok[j].name,
                                   "best_price": ok[j].effective_price, "score": _sigmoid(float(sc[j]))})
            scores = [p["score"] for p in per_member]
            if excluded or min(scores) < floor:
                results.append({"restaurant_id": r["id"], "name": r.get("name"), "score": 0.0, "excluded": True,
                                "at_risk": [p["name"] for p in per_member if p["score"] < floor or p["best"] is None]})
                continue
            g = 0.6 * min(scores) + 0.4 * float(np.mean(scores))
            weakest = min(per_member, key=lambda p: p["score"])
            who = weakest["name"] or "everyone"
            results.append({"restaurant_id": r["id"], "name": r.get("name"), "score": round(g, 4), "excluded": False,
                            "members": per_member, "at_risk": [p["name"] for p in per_member if p["score"] < 0.3],
                            "reason": f"Even {who} gets a {weakest['best']} (₹{int(weakest['best_price'])})"})
        return sorted(results, key=lambda x: -x["score"])

    # ---------------------------------------------------------- deal matching
    def match_deal(self, deal_dish: dict, users: list[dict], cap: int = 200) -> list[dict]:
        """users: [{user_id, history, is_veg, budget}]. Returns users ranked by taste for this dish."""
        d = Dish.from_any(deal_dish)
        ranked = []
        hist_users = [u for u in users if (not u.get("is_veg") or d.is_veg) and u.get("budget", 1e9) >= d.effective_price]
        if not hist_users:
            return []
        ix = self.resolve(d)
        with torch.no_grad():
            v = self.model.item_repr(torch.tensor([ix]))[0] if ix else self._item_vec_unknown(d)
            for b in range(0, len(hist_users), 512):
                chunk = hist_users[b:b + 512]
                seqs = [self.history_items(u.get("history", [])) for u in chunk]
                has = [i for i, s in enumerate(seqs) if s]
                if has:
                    seq = torch.tensor(np.stack([pad_left(np.array(seqs[i]), self.L) for i in has]))
                    tod = (seq != 0).long() * 3
                    sc = (self.model.user_vector(seq, tod) @ v).numpy()
                    for i, s in zip(has, sc):
                        ranked.append({"user_id": chunk[i]["user_id"], "score": round(_sigmoid(float(s)), 4)})
        ranked.sort(key=lambda x: -x["score"])
        return ranked[:cap]
