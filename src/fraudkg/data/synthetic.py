"""Générateur d'un graphe de type YelpChi (démonstration hors-ligne et tests).

ATTENTION : jeu de données SYNTHÉTIQUE. Les performances obtenues dessus ne disent rien
des performances sur YelpChi réel. Le signal est volontairement faible (camouflage).
"""
from __future__ import annotations

import numpy as np
from scipy import sparse

from .loader import GraphData


def _clique_edges(groups: list[np.ndarray], max_group: int = 30):
    rows, cols = [], []
    for g in groups:
        g = g[:max_group]
        if len(g) < 2:
            continue
        r, c = np.meshgrid(g, g)
        mask = r != c
        rows.append(r[mask]); cols.append(c[mask])
    if not rows:
        return np.array([], dtype=int), np.array([], dtype=int)
    return np.concatenate(rows), np.concatenate(cols)


def make_synthetic_graph(n_nodes: int = 4000, spam_rate: float = 0.15, n_features: int = 32,
                         seed: int = 42) -> GraphData:
    rng = np.random.default_rng(seed)
    y = (rng.random(n_nodes) < spam_rate * 0.3).astype(np.int64)   # spam « isolé »

    # Utilisateurs : les fraudeurs écrivent davantage d'avis (groupes plus grands).
    users = np.empty(n_nodes, dtype=np.int64)
    uid, i = 0, 0
    order = rng.permutation(n_nodes)
    while i < n_nodes:
        idx = order[i:i + int(rng.integers(1, 4))]
        spam_user = rng.random() < spam_rate * 0.33
        if spam_user:
            idx = order[i:i + int(rng.integers(3, 8))]
            y[idx] = (rng.random(len(idx)) < 0.8).astype(np.int64)
        users[idx] = uid; uid += 1; i += len(idx)

    # Produits (≈ 1 produit pour 40 avis), avis spam concentrés sur quelques produits cibles.
    n_prod = max(5, n_nodes // 40)
    p_weights = np.ones(n_prod); p_weights[: max(1, n_prod // 10)] = 6.0
    p_weights /= p_weights.sum()
    prods = np.where(y == 1, rng.choice(n_prod, n_nodes, p=p_weights), rng.integers(0, n_prod, n_nodes))
    months = rng.integers(0, 12, n_nodes)
    stars = np.where(y == 1, rng.choice([1, 5], n_nodes), rng.integers(1, 6, n_nodes))

    def groups_by(key: np.ndarray):
        return [np.where(key == k)[0] for k in np.unique(key)]

    rels = {}
    for name, key in (("R-U-R", users), ("R-T-R", prods * 100 + months), ("R-S-R", prods * 10 + stars)):
        r, c = _clique_edges(groups_by(key), max_group=25 if name != "R-U-R" else 10)
        rels[name] = sparse.csr_matrix((np.ones(len(r), dtype=np.float32), (r, c)),
                                       shape=(n_nodes, n_nodes))

    x = rng.normal(0, 1, (n_nodes, n_features)).astype(np.float32)
    informative = rng.choice(n_features, 6, replace=False)
    x[:, informative] += (0.45 * y[:, None]).astype(np.float32)     # signal faible
    return GraphData(x, y, rels, [f"f{i:02d}" for i in range(n_features)],
                     name="YelpChi-synthetic", synthetic=True)
