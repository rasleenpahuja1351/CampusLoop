"""Train SASRec on order sequences.

Leave-one-out split: each user's last order is the test target, the one before
it is the validation target. Reports HitRate@4 and NDCG@4 two ways:
  * menu@4: rank the true dish among its own restaurant's menu (what the product does)
  * sampled@4: rank among 100 random negatives (the usual SASRec protocol)
and compares with a popularity baseline.

Run:  python -m ml.sasrec.train [--epochs 30]
"""
from __future__ import annotations

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F

from ml.sasrec.model import SASRec
from ml.paths import ARTIFACTS, DATA

PRICE_EDGES = [80, 120, 160, 220, 300]


def price_band(p: float) -> int:
    return 1 + int(np.searchsorted(PRICE_EDGES, p, side="right"))


def tod_bucket(hour: int) -> int:
    if 11 <= hour < 17:
        return 1
    if 17 <= hour < 21:
        return 2
    if 21 <= hour <= 23:
        return 3
    return 4


class Vocab:
    def __init__(self, dishes: pd.DataFrame, restaurants: pd.DataFrame):
        self.dish_ids = dishes.id.tolist()
        self.idx = {d: i + 1 for i, d in enumerate(self.dish_ids)}
        self.rest_idx = {r: i + 1 for i, r in enumerate(restaurants.id.tolist())}
        self.item_rest = np.zeros(len(self.idx) + 1, dtype=np.int64)
        self.item_price = np.zeros(len(self.idx) + 1, dtype=np.int64)
        self.item_veg = np.zeros(len(self.idx) + 1, dtype=np.int64)
        for d in dishes.itertuples():
            i = self.idx[d.id]
            self.item_rest[i] = self.rest_idx[d.restaurant_id]
            self.item_price[i] = price_band(d.price)
            self.item_veg[i] = 1 + int(d.is_veg)

    def to_json(self):
        return {"dish_ids": self.dish_ids, "rest_ids": list(self.rest_idx.keys())}


def build_sequences(orders: pd.DataFrame, vocab: Vocab):
    orders = orders.sort_values(["user_id", "ordered_at"])
    hours = pd.to_datetime(orders.ordered_at).dt.hour.to_numpy()
    orders = orders.assign(item=orders.dish_id.map(vocab.idx), tod=[tod_bucket(h) for h in hours])
    seqs = {}
    for uid, g in orders.groupby("user_id", sort=False):
        seqs[uid] = (g.item.to_numpy(), g.tod.to_numpy())
    return seqs


def pad_left(a, L):
    a = a[-L:]
    out = np.zeros(L, dtype=np.int64)
    if len(a):
        out[-len(a):] = a
    return out


def make_train_arrays(seqs, n_items, L, rng, holdout=2):
    S, P, N, TD = [], [], [], []
    for items, tods in seqs.values():
        n_tr = len(items) - holdout if len(items) > holdout + 1 else len(items) - 1
        tr_items = items[:n_tr]
        if len(tr_items) < 2:
            continue
        inp, tgt, td = tr_items[:-1], tr_items[1:], tods[1:n_tr]
        seen = set(tr_items.tolist())
        neg = rng.integers(1, n_items + 1, size=len(tgt))
        for k in range(len(neg)):
            while neg[k] in seen:
                neg[k] = rng.integers(1, n_items + 1)
        S.append(pad_left(inp, L)); P.append(pad_left(tgt, L)); N.append(pad_left(neg, L)); TD.append(pad_left(td, L))
    return (torch.tensor(np.stack(S)), torch.tensor(np.stack(P)), torch.tensor(np.stack(N)), torch.tensor(np.stack(TD)))


def evaluate(model, seqs, vocab, dishes, L, which="test", k=4, n_neg=100, rng=None, pop=None):
    """which='test' -> predict last item from all before; 'valid' -> second last."""
    rng = rng or np.random.default_rng(0)
    off = 1 if which == "test" else 2
    menu = dishes.assign(item=dishes.id.map(vocab.idx)).groupby("restaurant_id").item.apply(np.array).to_dict()
    item_rest = {vocab.idx[d.id]: d.restaurant_id for d in dishes.itertuples()}
    hits_m = ndcg_m = hits_s = ndcg_s = hits_pop = n = 0
    model.eval()
    users = [u for u, (it, _) in seqs.items() if len(it) > off + 1]
    for b in range(0, len(users), 512):
        batch = users[b:b + 512]
        seq = torch.tensor(np.stack([pad_left(seqs[u][0][:-off], L) for u in batch]))
        tod = torch.tensor(np.stack([pad_left(seqs[u][1][1:len(seqs[u][0]) - off + 1], L) for u in batch]))
        with torch.no_grad():
            uvec = model.user_vector(seq, tod)
            all_scores = (uvec @ model.item_repr(torch.arange(vocab.item_rest.shape[0])).T).numpy()
        for j, u in enumerate(batch):
            tgt = seqs[u][0][-off]
            cands = menu[item_rest[tgt]]
            sc = all_scores[j, cands]
            rank = int((sc > all_scores[j, tgt]).sum())
            if rank < k:
                hits_m += 1
                ndcg_m += 1 / math.log2(rank + 2)
            if pop is not None:
                prank = int((pop[cands] > pop[tgt]).sum())
                hits_pop += prank < k
            negs = rng.integers(1, len(vocab.idx) + 1, size=n_neg)
            rank_s = int((all_scores[j, negs] > all_scores[j, tgt]).sum())
            if rank_s < k:
                hits_s += 1
                ndcg_s += 1 / math.log2(rank_s + 2)
            n += 1
    return {"menu_hr@4": hits_m / n, "menu_ndcg@4": ndcg_m / n, "sampled_hr@4": hits_s / n,
            "sampled_ndcg@4": ndcg_s / n, "pop_menu_hr@4": (hits_pop / n) if pop is not None else None, "n_users": n}


def train(epochs: int = 60, L: int = 50, d: int = 64, lr: float = 2e-3, batch: int = 128, seed: int = 7,
          data_dir: Path = DATA, out_dir: Path = ARTIFACTS, extra_orders: pd.DataFrame | None = None):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    torch.set_num_threads(max(1, torch.get_num_threads()))
    dishes = pd.read_csv(data_dir / "dishes.csv")
    restaurants = pd.read_csv(data_dir / "restaurants.csv")
    orders = pd.read_csv(data_dir / "orders.csv")
    if extra_orders is not None and len(extra_orders):
        orders = pd.concat([orders, extra_orders[orders.columns.intersection(extra_orders.columns)]], ignore_index=True)
    vocab = Vocab(dishes, restaurants)
    orders = orders[orders.dish_id.isin(vocab.idx)]
    seqs = build_sequences(orders, vocab)
    n_items = len(vocab.idx)
    model = SASRec(n_items, len(vocab.rest_idx), max_len=L, d=d)
    model.register_item_features(vocab.item_rest, vocab.item_price, vocab.item_veg)
    opt = torch.optim.Adam(model.parameters(), lr=lr, betas=(0.9, 0.98))
    pop = np.bincount(orders.dish_id.map(vocab.idx), minlength=n_items + 1).astype(float)

    best, best_state, history = -1.0, None, []
    t0 = time.time()
    for ep in range(1, epochs + 1):
        S, P, N, TD = make_train_arrays(seqs, n_items, L, rng)
        perm = torch.randperm(len(S))
        model.train()
        tot = 0.0
        for i in range(0, len(S), batch):
            idx = perm[i:i + batch]
            pl, nl = model(S[idx], P[idx], N[idx], TD[idx])
            mask = P[idx] != 0
            loss = (F.binary_cross_entropy_with_logits(pl[mask], torch.ones_like(pl[mask]))
                    + F.binary_cross_entropy_with_logits(nl[mask], torch.zeros_like(nl[mask])))
            loss = loss + 1e-5 * model.item_emb.weight.norm()
            opt.zero_grad()
            loss.backward()
            opt.step()
            tot += loss.item() * len(idx)
        if ep % 5 == 0 or ep == epochs:
            v = evaluate(model, seqs, vocab, dishes, L, "valid")
            history.append({"epoch": ep, "loss": tot / len(S), **v})
            print(f"epoch {ep:3d} loss {tot / len(S):.4f} valid menu_hr@4 {v['menu_hr@4']:.3f} ({time.time() - t0:.0f}s)", flush=True)
            if v["menu_hr@4"] > best:
                best = v["menu_hr@4"]
                best_state = {k: t.clone() for k, t in model.state_dict().items()}
    model.load_state_dict(best_state)
    test = evaluate(model, seqs, vocab, dishes, L, "test", pop=pop)
    print("test:", json.dumps(test, indent=2))
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = {"n_items": n_items, "n_restaurants": len(vocab.rest_idx), "max_len": L, "d": d}
    torch.save({"state_dict": model.state_dict(), "config": cfg}, out_dir / "sasrec.pt")
    (out_dir / "sasrec_vocab.json").write_text(json.dumps(vocab.to_json()))
    metrics = {"model": "sasrec", "test": test, "history": history, "trained_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "train_seconds": round(time.time() - t0, 1), "config": cfg}
    (out_dir / "sasrec_metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=60)
    a = ap.parse_args()
    train(epochs=a.epochs)
