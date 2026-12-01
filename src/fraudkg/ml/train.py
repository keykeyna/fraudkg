"""Orchestration de l'entraînement : baselines + GNN, métriques, scores en base, explications."""
from __future__ import annotations

import json

import numpy as np

from .. import config
from ..db import Database
from ..services.pipeline import load_graph
from .baseline import run_baselines
from .metrics import make_splits, threshold_for_precision


def run_training(db: Database, *, seed: int = 42, epochs: int = 200, hidden: int = 64,
                 use_gnn: bool = True, n_explain: int = 300, log=print) -> dict:
    g = load_graph()
    ds = db.latest_dataset()
    ds_id = ds["id"] if ds else None
    splits = make_splits(g.labels, seed=seed)
    log(f"Graphe : {g.n_nodes} avis, {g.n_edges} arêtes, {g.n_spam} spam "
        f"({100*g.n_spam/g.n_nodes:.1f} %) — split {[len(s) for s in splits]}")
    split_info = {"train": len(splits[0]), "val": len(splits[1]), "test": len(splits[2]), "seed": seed}
    # La partition est conservée en base : un score « train » est mesuré sur des avis vus à
    # l'entraînement et ne doit pas être présenté comme une détection évaluée.
    db.set_splits({"train": splits[0], "val": splits[1], "test": splits[2]})

    log("Modèles de référence (sans graphe)…")
    base = run_baselines(g.features, g.labels, splits, seed)
    for name, res in base.items():
        db.add_model_run(name, "baseline", res["metrics"], dataset_id=ds_id,
                         params={**res["params"], "split": split_info},
                         confusion=res["metrics"]["test"]["confusion"])
        t = res["metrics"]["test"]
        log(f"  {name}: AUC={t['auc']:.3f} recall={t['recall']:.3f} precision={t['precision']:.3f}")

    imp = base["baseline_rf"].get("feature_importances")
    if imp:
        order_f = np.argsort(-np.asarray(imp))[:15]
        (config.ARTIFACT_DIR / "rf_feature_importances.json").write_text(json.dumps(
            [{"feature": g.feature_names[i], "importance": round(float(imp[i]), 5)} for i in order_f],
            indent=2))

    final_scores, final_thr, final_name = base["baseline_rf"]["scores"], base["baseline_rf"]["threshold"], "baseline_rf"
    gnn_scores = None
    explanations: dict[int, dict] = {}

    if use_gnn:
        from .explain import explain_nodes
        from .gnn import train_gnn
        import torch
        log("GNN relationnel (GraphSAGE multi-relations)…")
        res = train_gnn(g.features, g.labels, g.relations, splits, hidden=hidden, epochs=epochs,
                        seed=seed, log=log)
        t = res["metrics"]["test"]
        log(f"  GNN: AUC={t['auc']:.3f} recall={t['recall']:.3f} precision={t['precision']:.3f}")
        db.add_model_run("gnn_rel_sage", "gnn", res["metrics"], dataset_id=ds_id,
                         params={**res["params"], "split": split_info},
                         confusion=t["confusion"], history=res["history"])
        gnn_scores, final_scores, final_thr, final_name = res["scores"], res["scores"], res["threshold"], "gnn_rel_sage"
        torch.save({"state_dict": res["model"].state_dict(), "scaler": res["scaler"],
                    "threshold": final_thr, "relations": list(g.relations),
                    "in_dim": g.features.shape[1], "params": res["params"]},
                   config.ARTIFACT_DIR / "gnn.pt")
        order = np.argsort(-final_scores)[:n_explain]
        log(f"Explications des {len(order)} alertes les plus fortes…")
        explanations = explain_nodes(res["model"], res["x_tensor"], res["adjs"], g.relations,
                                     final_scores, final_thr, order.tolist(), g.feature_names)

    # --- seuils d'alerte pour le statut automatique --------------------------------------
    va = splits[1]
    thr_conf = threshold_for_precision(g.labels[va], final_scores[va], 0.5)
    if thr_conf is None:
        thr_conf = float(np.quantile(final_scores, 0.99))
    thr_conf = max(thr_conf, final_thr)
    cfg = {"model": final_name, "threshold_suspect": final_thr, "threshold_confirmed": thr_conf,
           "seed": seed, "split": split_info,
           "note": "Scores des avis de la partition 'train' non évaluatifs (vus à l'entraînement)."}
    (config.ARTIFACT_DIR / "alert_config.json").write_text(json.dumps(cfg, indent=2))

    def status(s: float) -> str:
        return "confirmed" if s >= thr_conf else ("suspect" if s >= final_thr else "ok")

    rows = []
    for i in range(g.n_nodes):
        s = float(final_scores[i]); st = status(s)
        rows.append((float(gnn_scores[i]) if gnn_scores is not None else None,
                     float(base["baseline_rf"]["scores"][i]), s, st, i))
    with db.connect() as con:   # ne touche pas aux statuts forcés par l'administrateur
        con.executemany(
            "UPDATE reviews SET gnn_score=?, baseline_score=?, score=?, auto_status=?, "
            "status=CASE WHEN admin_status IS NULL THEN ? ELSE status END "
            "WHERE node_idx=? AND source IN ('yelpchi','synthetic')",
            [(a, b, c, d, d, i) for a, b, c, d, i in rows])
    if explanations:
        db.save_explanations("gnn", {f"Y{n}": e for n, e in explanations.items()})
    db.audit("system", "train", final_name, cfg)
    return cfg
