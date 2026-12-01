"""GNN relationnel (GraphSAGE multi-relations) en PyTorch pur — sans dépendance à PyG/DGL.

Pour chaque couche :  h' = ReLU( W_self·h  +  Σ_r  A_r_norm · (W_r·h) )
où A_r_norm est l'adjacence de la relation r normalisée par ligne (moyenne des voisins).
Les 3 relations de YelpChi (R-U-R, R-T-R, R-S-R) ont chacune leurs propres poids, ce qui
permet d'ablater une relation à l'inférence pour EXPLIQUER une alerte (voir explain.py).
"""
from __future__ import annotations

import copy
import random
import time

import numpy as np
from scipy import sparse
from sklearn.metrics import roc_auc_score

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
except ImportError as e:  # pragma: no cover
    raise ImportError("PyTorch est requis pour le GNN : pip install -r requirements-ml.txt") from e

from .metrics import best_threshold_f1, compute_metrics


def set_seed(seed: int) -> None:
    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)


def to_torch_adj(adj: sparse.csr_matrix) -> "torch.Tensor":
    """Adjacence normalisée par ligne (moyenne des voisins), tenseur creux COO."""
    a = sparse.csr_matrix(adj, dtype=np.float32)
    deg = np.asarray(a.sum(axis=1)).ravel()
    deg[deg == 0] = 1.0
    coo = (sparse.diags(1.0 / deg) @ a).tocoo()
    idx = torch.from_numpy(np.vstack([coo.row, coo.col]).astype(np.int64))
    return torch.sparse_coo_tensor(idx, torch.from_numpy(coo.data.astype(np.float32)), coo.shape).coalesce()


class RelationalSAGE(nn.Module):
    def __init__(self, in_dim: int, hidden: int, relations: list[str], n_layers: int = 2,
                 dropout: float = 0.3):
        super().__init__()
        self.relations, self.dropout = list(relations), dropout
        dims = [in_dim] + [hidden] * n_layers
        self.self_lin = nn.ModuleList([nn.Linear(dims[i], dims[i + 1]) for i in range(n_layers)])
        self.rel_lin = nn.ModuleList([
            nn.ModuleDict({r: nn.Linear(dims[i], dims[i + 1], bias=False) for r in self.relations})
            for i in range(n_layers)])
        self.out = nn.Linear(hidden, 2)

    def forward(self, x, adjs: dict, skip: tuple[str, ...] = ()):
        h = x
        for self_lin, rel_lin in zip(self.self_lin, self.rel_lin):
            agg = self_lin(h)
            for r in self.relations:
                if r in adjs and r not in skip:
                    agg = agg + torch.sparse.mm(adjs[r], rel_lin[r](h))
            h = F.dropout(F.relu(agg), p=self.dropout, training=self.training)
        return self.out(h)


def train_gnn(x: np.ndarray, y: np.ndarray, relations: dict, splits, *, hidden: int = 64,
              n_layers: int = 2, dropout: float = 0.3, lr: float = 0.01, weight_decay: float = 5e-4,
              epochs: int = 200, patience: int = 40, seed: int = 42, log=print) -> dict:
    """Entraînement plein-lot. Les labels ne servent QUE dans la perte sur les nœuds d'entraînement."""
    set_seed(seed)
    tr, va, te = splits
    # Standardisation ajustée sur le train uniquement (pas de fuite d'information)
    mu, sd = x[tr].mean(0), x[tr].std(0) + 1e-6
    xt = torch.from_numpy(((x - mu) / sd).astype(np.float32))
    yt = torch.from_numpy(y)
    adjs = {r: to_torch_adj(a) for r, a in relations.items()}
    model = RelationalSAGE(x.shape[1], hidden, list(relations), n_layers, dropout)
    opt = torch.optim.Adam(model.parameters(), lr=lr, weight_decay=weight_decay)
    pos = float(y[tr].sum()); neg = float(len(tr) - pos)
    weight = torch.tensor([1.0, neg / max(pos, 1.0)], dtype=torch.float32)   # classes déséquilibrées
    tr_t = torch.from_numpy(tr)

    best_auc, best_state, bad, history = -1.0, None, 0, {"epoch": [], "loss": [], "val_auc": []}
    t0 = time.time()
    for ep in range(1, epochs + 1):
        model.train(); opt.zero_grad()
        logits = model(xt, adjs)
        loss = F.cross_entropy(logits[tr_t], yt[tr_t], weight=weight)
        loss.backward(); opt.step()

        model.eval()
        with torch.no_grad():
            prob = torch.softmax(model(xt, adjs), 1)[:, 1].numpy()
        val_auc = float(roc_auc_score(y[va], prob[va]))
        history["epoch"].append(ep); history["loss"].append(float(loss)); history["val_auc"].append(val_auc)
        if val_auc > best_auc:
            best_auc, best_state, bad = val_auc, copy.deepcopy(model.state_dict()), 0
        else:
            bad += 1
        if ep % 20 == 0 or ep == 1:
            log(f"  epoch {ep:3d}  loss={float(loss):.4f}  val_auc={val_auc:.4f}")
        if bad >= patience:
            log(f"  arrêt anticipé à l'epoch {ep} (meilleure val_auc={best_auc:.4f})")
            break

    model.load_state_dict(best_state); model.eval()
    with torch.no_grad():
        scores = torch.softmax(model(xt, adjs), 1)[:, 1].numpy()
    thr = best_threshold_f1(y[va], scores[va])
    return {
        "model": model, "scores": scores, "threshold": thr, "x_tensor": xt, "adjs": adjs,
        "scaler": {"mean": mu.tolist(), "std": sd.tolist()},
        "metrics": {"test": compute_metrics(y[te], scores[te], thr),
                    "val": compute_metrics(y[va], scores[va], thr)},
        "history": history,
        "params": {"hidden": hidden, "n_layers": n_layers, "dropout": dropout, "lr": lr,
                   "weight_decay": weight_decay, "epochs_run": len(history["epoch"]),
                   "seed": seed, "class_weight_pos": float(weight[1]),
                   "train_time_s": round(time.time() - t0, 1)},
    }
