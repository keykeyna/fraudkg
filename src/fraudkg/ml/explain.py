"""Explication d'une alerte GNN : quels éléments motivent le score d'un avis ?

Trois sources d'évidence, toutes calculées sur le modèle entraîné :
 1. Attribution des caractéristiques propres (gradient × entrée, sur l'avis lui-même).
 2. Ablation de relation : chute du score quand on retire R-U-R / R-T-R / R-S-R.
 3. Voisinage : nombre de voisins par relation et part de voisins eux-mêmes suspects.
L'attribution par gradient est une approximation locale, pas une preuve causale.
"""
from __future__ import annotations

import numpy as np
import torch


def explain_nodes(model, x: "torch.Tensor", adjs: dict, relations_csr: dict, scores: np.ndarray,
                  threshold: float, nodes: list[int], feature_names: list[str],
                  top_k: int = 5) -> dict[int, dict]:
    model.eval()
    out: dict[int, dict] = {}
    with torch.no_grad():
        base_logit = model(x, adjs)
        base_prob = torch.softmax(base_logit, 1)[:, 1].numpy()
        ablated = {r: torch.softmax(model(x, adjs, skip=(r,)), 1)[:, 1].numpy() for r in adjs}

    for node in nodes:
        xg = x.clone().requires_grad_(True)
        logits = model(xg, adjs)
        (logits[node, 1] - logits[node, 0]).backward()
        attr = (xg.grad[node] * x[node]).detach().numpy()
        order = np.argsort(-np.abs(attr))[:top_k]

        rel_info = []
        for r, a in relations_csr.items():
            nb = a.indices[a.indptr[node]:a.indptr[node + 1]]
            rel_info.append({
                "relation": r, "n_neighbors": int(len(nb)),
                "suspect_neighbor_share": float((scores[nb] >= threshold).mean()) if len(nb) else 0.0,
                "score_drop_if_removed": float(base_prob[node] - ablated[r][node]),
            })
        rel_info.sort(key=lambda d: -d["score_drop_if_removed"])
        out[node] = {
            "model": "gnn", "score": float(base_prob[node]), "threshold": float(threshold),
            "top_features": [{"feature": feature_names[i], "attribution": float(attr[i]),
                              "value": float(x[node, i])} for i in order],
            "relations": rel_info,
            "summary": _summary(rel_info, float(base_prob[node]), threshold),
        }
    return out


def _summary(rel_info: list[dict], score: float, thr: float) -> str:
    top = rel_info[0] if rel_info else None
    parts = [f"Score GNN {score:.2f} (seuil d'alerte {thr:.2f})."]
    if top and top["score_drop_if_removed"] > 0.02:
        parts.append(f"La relation {top['relation']} contribue le plus "
                     f"(−{top['score_drop_if_removed']:.2f} si retirée ; "
                     f"{top['n_neighbors']} voisins, {top['suspect_neighbor_share']*100:.0f} % suspects).")
    return " ".join(parts)
