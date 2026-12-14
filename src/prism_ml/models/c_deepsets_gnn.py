"""Model C - Deep Sets over neighbours + 2-layer GraphSAGE over the target's call graph.

Neighbours form an unordered set of any size, so they are encoded with a shared network
phi and summed (permutation invariant). A microservice target (e.g. Online Boutique) is a
graph of services; two GraphSAGE layers let a stressed back-end service influence the
front-end embedding, and the readout is weighted by each service's share of latency.
Single-service targets are a one-node graph, so the same model handles both.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import torch
from torch import nn

from .. import features as F
from .base import InterferenceModel

torch.set_num_threads(int(__import__("os").environ.get("PRISM_TORCH_THREADS", "1")))


def _safe_sd(sd: np.ndarray) -> np.ndarray:
    # a feature that is constant in training (e.g. node size when only one node type is seen)
    # must not be blown up at prediction time
    return np.where(sd < 1e-3, 1.0, sd).astype(np.float32)


def _graph_tensors(g: dict) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    nodes = g["nodes"]
    x = torch.tensor([[float(n.get("cpu_cores", 0)), float(n.get("mem_mb", 0)) / 1000.0, float(n.get("latency_share", 0))]
                      for n in nodes], dtype=torch.float32)
    n = len(nodes)
    A = torch.zeros(n, n)
    for a, b in g.get("edges", []):
        A[a, b] = 1.0
        A[b, a] = 1.0
    deg = A.sum(1, keepdim=True).clamp(min=1.0)
    w = x[:, 2:3].clamp(min=1e-3)
    return x, A / deg, w / w.sum()


class SAGE(nn.Module):
    def __init__(self, d_in: int, d: int):
        super().__init__()
        self.l1_self, self.l1_nb = nn.Linear(d_in, d), nn.Linear(d_in, d, bias=False)
        self.l2_self, self.l2_nb = nn.Linear(d, d), nn.Linear(d, d, bias=False)

    def forward(self, x, A_norm, w):
        h = torch.relu(self.l1_self(x) + self.l1_nb(A_norm @ x))
        h = torch.relu(self.l2_self(h) + self.l2_nb(A_norm @ h))
        return (w * h).sum(0)                       # latency-weighted readout


class Net(nn.Module):
    def __init__(self, d_flat: int, d_set: int, d: int = 32):
        super().__init__()
        self.sage = SAGE(3, d)
        self.phi = nn.Sequential(nn.Linear(d_set, d), nn.ReLU(), nn.Linear(d, d), nn.ReLU())
        self.rho = nn.Sequential(nn.Linear(d + d + d_flat, 64), nn.ReLU(), nn.Linear(64, 32), nn.ReLU(), nn.Linear(32, 1))

    def forward(self, flat, sets, mask, graph_emb):
        s = (self.phi(sets) * mask.unsqueeze(-1)).sum(1)
        z = torch.cat([graph_emb, s, flat], dim=1)
        return 1.0 + nn.functional.softplus(self.rho(z)).squeeze(-1)


class DeepSetsGNN(InterferenceModel):
    family = "C"
    name = "Deep Sets + GNN"

    # flat inputs = target fingerprint + node signals + load (neighbours go through the set encoder)
    def _flat_cols(self):
        return [c for c in self.cols if not c.startswith("nb_")]

    def _prep(self, df: pd.DataFrame, X: pd.DataFrame):
        flat = X[self._flat_cols()].to_numpy(np.float32)
        sets, graphs = F.structured(df)
        k = max(1, max(len(s) for s in sets))
        S = np.zeros((len(sets), k, len(F.SET_FIELDS)), np.float32)
        M = np.zeros((len(sets), k), np.float32)
        for i, s in enumerate(sets):
            if len(s):
                S[i, : len(s)] = s
                M[i, : len(s)] = 1
        keys = [json.dumps(g, sort_keys=True) for g in graphs]
        return flat, S, M, keys, graphs

    def _graph_emb(self, keys, graphs):
        cache: dict[str, torch.Tensor] = {}
        out = []
        for k, g in zip(keys, graphs, strict=True):
            if k not in cache:
                cache[k] = self.net.sage(*_graph_tensors(g))
            out.append(cache[k])
        return torch.stack(out)

    def _fit(self, df, X, y):
        torch.manual_seed(self.seed)
        flat, S, M, keys, graphs = self._prep(df, X)
        self.mu_, self.sd_ = flat.mean(0), _safe_sd(flat.std(0))
        self.smu_ = S.reshape(-1, S.shape[-1])[M.reshape(-1) > 0].mean(0) if M.sum() else np.zeros(S.shape[-1], np.float32)
        self.ssd_ = _safe_sd(S.reshape(-1, S.shape[-1])[M.reshape(-1) > 0].std(0)) if M.sum() else np.ones(S.shape[-1], np.float32)
        flat_t = torch.tensor((flat - self.mu_) / self.sd_)
        S_t = torch.tensor((S - self.smu_) / self.ssd_)
        M_t = torch.tensor(M)
        y_t = torch.tensor(np.asarray(y, np.float32))
        self.net = Net(flat.shape[1], S.shape[-1])
        opt = torch.optim.AdamW(self.net.parameters(), lr=self.params.get("lr", 3e-3), weight_decay=1e-4)
        epochs = self.params.get("epochs", 160)
        bs = 64
        n = len(y_t)
        g = torch.Generator().manual_seed(self.seed)
        self.net.train()
        for _ in range(epochs):
            perm = torch.randperm(n, generator=g)
            for i in range(0, n, bs):
                b = perm[i:i + bs]
                ge = self._graph_emb([keys[j] for j in b.tolist()], [graphs[j] for j in b.tolist()])
                pred = self.net(flat_t[b], S_t[b], M_t[b], ge)
                loss = nn.functional.huber_loss(pred, y_t[b], delta=0.25)
                opt.zero_grad()
                loss.backward()
                opt.step()
        self.net.eval()

    def _predict(self, df, X):
        flat, S, M, keys, graphs = self._prep(df, X)
        with torch.no_grad():
            ge = self._graph_emb(keys, graphs)
            m = self.net(torch.tensor((flat - self.mu_) / self.sd_), torch.tensor((S - self.smu_) / self.ssd_),
                         torch.tensor(M), ge).numpy()
        return m, m

    def summary(self) -> dict:
        n = sum(p.numel() for p in self.net.parameters()) if hasattr(self, "net") else 0
        return {"parameters": int(n)}
