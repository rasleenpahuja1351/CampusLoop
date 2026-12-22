"""SASRec: self-attentive sequential recommendation (Kang & McAuley, 2018).

2 causal self-attention blocks, hidden size 64, max length 50. Item
representations add side features (restaurant, price band, veg flag, time of day
of the order) to the item-id embedding, as in the implementation plan.
"""
from __future__ import annotations

import torch
import torch.nn as nn


class PointWiseFFN(nn.Module):
    def __init__(self, d: int, dropout: float):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Dropout(dropout), nn.Linear(d, d), nn.Dropout(dropout))

    def forward(self, x):
        return self.net(x)


class SASRecBlock(nn.Module):
    def __init__(self, d: int, heads: int, dropout: float):
        super().__init__()
        self.ln1 = nn.LayerNorm(d)
        self.attn = nn.MultiheadAttention(d, heads, dropout=dropout, batch_first=True)
        self.ln2 = nn.LayerNorm(d)
        self.ffn = PointWiseFFN(d, dropout)

    def forward(self, x, causal_mask, pad_mask):
        # Causal mask only, as in the reference SASRec: padded positions are zeroed
        # (timeline mask), so every query row always has at least one key to attend to.
        h = self.ln1(x)
        a, _ = self.attn(h, h, h, attn_mask=causal_mask, need_weights=False)
        x = x + a
        x = x + self.ffn(self.ln2(x))
        return x * (~pad_mask).unsqueeze(-1)


class SASRec(nn.Module):
    def __init__(self, n_items: int, n_restaurants: int, max_len: int = 50, d: int = 64, n_blocks: int = 2,
                 heads: int = 2, dropout: float = 0.1, n_price_bands: int = 6, n_tod: int = 4):
        super().__init__()
        self.n_items, self.max_len, self.d = n_items, max_len, d
        # index 0 is padding everywhere
        self.item_emb = nn.Embedding(n_items + 1, d, padding_idx=0)
        self.rest_emb = nn.Embedding(n_restaurants + 1, d, padding_idx=0)
        self.price_emb = nn.Embedding(n_price_bands + 1, d, padding_idx=0)
        self.veg_emb = nn.Embedding(3, d, padding_idx=0)
        self.tod_emb = nn.Embedding(n_tod + 1, d, padding_idx=0)
        self.pos_emb = nn.Embedding(max_len, d)
        self.drop = nn.Dropout(dropout)
        self.blocks = nn.ModuleList([SASRecBlock(d, heads, dropout) for _ in range(n_blocks)])
        self.ln = nn.LayerNorm(d)
        # side-feature lookup tables for items (filled by register_item_features)
        self.register_buffer("item_rest", torch.zeros(n_items + 1, dtype=torch.long))
        self.register_buffer("item_price", torch.zeros(n_items + 1, dtype=torch.long))
        self.register_buffer("item_veg", torch.zeros(n_items + 1, dtype=torch.long))
        nn.init.normal_(self.item_emb.weight, std=0.05)

    def register_item_features(self, rest, price, veg):
        self.item_rest.copy_(torch.as_tensor(rest, dtype=torch.long))
        self.item_price.copy_(torch.as_tensor(price, dtype=torch.long))
        self.item_veg.copy_(torch.as_tensor(veg, dtype=torch.long))

    def item_repr(self, items: torch.Tensor) -> torch.Tensor:
        """Item vectors = id embedding + side-feature embeddings."""
        return (self.item_emb(items) + 0.5 * self.rest_emb(self.item_rest[items])
                + 0.5 * self.price_emb(self.item_price[items]) + 0.5 * self.veg_emb(self.item_veg[items]))

    def encode(self, seq: torch.Tensor, tod: torch.Tensor | None = None) -> torch.Tensor:
        """seq: (B, L) item ids, left padded with 0. Returns (B, L, d) hidden states."""
        B, L = seq.shape
        x = self.item_repr(seq) * (self.d ** 0.5)
        if tod is not None:
            x = x + self.tod_emb(tod)
        pos = torch.arange(L, device=seq.device).unsqueeze(0).expand(B, L)
        x = self.drop(x + self.pos_emb(pos))
        pad = seq == 0
        causal = torch.triu(torch.ones(L, L, dtype=torch.bool, device=seq.device), diagonal=1)
        x = x * (~pad).unsqueeze(-1)
        for blk in self.blocks:
            x = blk(x, causal, pad)
        return self.ln(x)

    def forward(self, seq, pos, neg, tod=None):
        h = self.encode(seq, tod)
        pos_logits = (h * self.item_repr(pos)).sum(-1)
        neg_logits = (h * self.item_repr(neg)).sum(-1)
        return pos_logits, neg_logits

    @torch.no_grad()
    def user_vector(self, seq: torch.Tensor, tod: torch.Tensor | None = None) -> torch.Tensor:
        return self.encode(seq, tod)[:, -1, :]

    @torch.no_grad()
    def score(self, seq: torch.Tensor, items: torch.Tensor, tod: torch.Tensor | None = None) -> torch.Tensor:
        """seq: (B, L); items: (B, K) or (K,). Returns (B, K) logits."""
        u = self.user_vector(seq, tod)
        if items.dim() == 1:
            return u @ self.item_repr(items).T
        return (u.unsqueeze(1) * self.item_repr(items)).sum(-1)
