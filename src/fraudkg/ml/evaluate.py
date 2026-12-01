"""Évaluation reproductible multi-graines : moyenne ± écart-type, ablation, rapport Markdown.

Pourquoi plusieurs graines : un seul découpage train/val/test peut donner un classement des
modèles dû au hasard. On répète donc le protocole complet (split → entraînement → seuil sur la
validation → métriques sur le test) et on rapporte la moyenne et l'écart-type. L'écart GNN −
référence est calculé graine par graine (comparaison appariée) : si sa moyenne n'est pas
nettement supérieure à son écart-type, la structure du graphe n'apporte rien de démontrable.
"""
from __future__ import annotations

import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .. import __version__, config
from ..data.loader import GraphData
from .baseline import run_baselines
from .metrics import make_splits

METRIC_KEYS = ("auc", "average_precision", "recall", "precision", "f1", "macro_f1", "precision_at_k")


def _agg(values: list[float]) -> dict:
    a = np.asarray(values, dtype=float)
    return {"mean": float(a.mean()), "std": float(a.std(ddof=1)) if len(a) > 1 else 0.0,
            "n": int(len(a)), "values": [round(float(v), 5) for v in a]}


def _torch_available() -> bool:
    try:
        import torch  # noqa: F401
        return True
    except ImportError:
        return False


def relation_ablation(res: dict, y: np.ndarray, test_idx: np.ndarray) -> dict[str, float]:
    """AUC test du GNN entraîné quand une relation est retirée à l'inférence (sans réentraîner)."""
    import torch
    from sklearn.metrics import roc_auc_score
    model, xt, adjs = res["model"], res["x_tensor"], res["adjs"]
    out = {}
    model.eval()
    with torch.no_grad():
        for r in adjs:
            p = torch.softmax(model(xt, adjs, skip=(r,)), 1)[:, 1].numpy()
            out[r] = float(roc_auc_score(y[test_idx], p[test_idx]))
    return out


def evaluate_models(g: GraphData, seeds: list[int], *, use_gnn: bool = True, epochs: int = 200,
                    hidden: int = 64, log=print) -> dict:
    """Répète le protocole sur `seeds` et agrège les métriques de test."""
    gnn_on = use_gnn and _torch_available()
    if use_gnn and not gnn_on:
        log("PyTorch absent : GNN ignoré, évaluation des modèles de référence seulement.")
    runs: dict[str, dict[str, list[float]]] = {}
    ablation: dict[str, dict[str, list[float]]] = {}
    importances: list[np.ndarray] = []
    gap: list[float] = []
    t0 = time.time()

    for seed in seeds:
        log(f"— graine {seed}")
        splits = make_splits(g.labels, seed=seed)
        base = run_baselines(g.features, g.labels, splits, seed)
        for name, res in base.items():
            t = res["metrics"]["test"]
            for k in METRIC_KEYS:
                runs.setdefault(name, {}).setdefault(k, []).append(t[k])
        if "feature_importances" in base["baseline_rf"]:
            importances.append(np.asarray(base["baseline_rf"]["feature_importances"]))
        if gnn_on:
            from .gnn import train_gnn
            res = train_gnn(g.features, g.labels, g.relations, splits, hidden=hidden,
                            epochs=epochs, seed=seed, log=lambda *_: None)
            t = res["metrics"]["test"]
            for k in METRIC_KEYS:
                runs.setdefault("gnn_rel_sage", {}).setdefault(k, []).append(t[k])
            gap.append(t["auc"] - base["baseline_rf"]["metrics"]["test"]["auc"])
            for rel, auc in relation_ablation(res, g.labels, splits[2]).items():
                ablation.setdefault(rel, {}).setdefault("auc", []).append(auc)
            log(f"   GNN AUC={t['auc']:.3f} · RF AUC={base['baseline_rf']['metrics']['test']['auc']:.3f}")

    summary = {name: {k: _agg(v) for k, v in m.items()} for name, m in runs.items()}
    imp = np.mean(importances, axis=0) if importances else None
    top_feat = []
    if imp is not None:
        for i in np.argsort(-imp)[:10]:
            top_feat.append({"feature": g.feature_names[i], "importance": round(float(imp[i]), 5)})
    return {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fraudkg_version": __version__, "python": platform.python_version(),
            "dataset": g.name, "synthetic": g.synthetic, "sha256": g.sha256,
            "n_nodes": g.n_nodes, "n_edges": g.n_edges, "n_spam": g.n_spam,
            "seeds": seeds, "split": "40 % train / 20 % val / 40 % test (stratifié)",
            "gnn": gnn_on, "epochs": epochs if gnn_on else None, "hidden": hidden if gnn_on else None,
            "duration_s": round(time.time() - t0, 1),
        },
        "models": summary,
        "gnn_minus_rf_auc": _agg(gap) if gap else None,
        "relation_ablation_auc": {r: _agg(v["auc"]) for r, v in ablation.items()},
        "rf_top_features": top_feat,
    }


def _pm(a: dict) -> str:
    return f"{a['mean']:.3f} ± {a['std']:.3f}"


def render_markdown(r: dict) -> str:
    m = r["meta"]
    lines = [
        "# Résultats d'évaluation (généré automatiquement)", "",
        f"*Généré le {m['generated_at']} · fraudkg {m['fraudkg_version']} · Python {m['python']}*", "",
    ]
    if m["synthetic"]:
        lines += ["> ⚠️ **Jeu de données SYNTHÉTIQUE** : ces chiffres valident la chaîne de traitement, "
                  "pas la détection de faux avis réels. Ne pas les citer comme résultats scientifiques.", ""]
    lines += [
        "## Protocole", "",
        f"- Jeu de données : **{m['dataset']}** — {m['n_nodes']} avis, {m['n_edges']} arêtes, "
        f"{m['n_spam']} spams ({100 * m['n_spam'] / m['n_nodes']:.1f} %)"
        + (f" — SHA-256 `{m['sha256']}`" if m["sha256"] else ""),
        f"- Découpage : {m['split']} ; graines : {', '.join(map(str, m['seeds']))}",
        "- Seuil de décision choisi sur la validation (maximisation du F1), appliqué au test.",
        "- Statistiques de normalisation du GNN calculées sur l'entraînement seul.",
        "- Valeurs : moyenne ± écart-type (ddof = 1) sur les graines, **jeu de test uniquement**.", "",
        "## Résultats (test)", "",
        "| Modèle | AUC | AP | Rappel | Précision | F1 | Précision@k* |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, d in r["models"].items():
        lines.append(f"| `{name}` | " + " | ".join(
            _pm(d[k]) for k in ("auc", "average_precision", "recall", "precision", "f1", "precision_at_k")) + " |")
    lines += ["", "\\* k = nombre de spams réels du jeu de test : part de vrais spams parmi les k avis "
              "les plus suspects (utilité d'une file de revue humaine).", ""]
    if r["gnn_minus_rf_auc"]:
        g = r["gnn_minus_rf_auc"]
        verdict = ("la structure du graphe apporte un gain mesurable"
                   if g["mean"] > 2 * g["std"] and g["mean"] > 0
                   else "pas de gain démontrable de la structure du graphe sur ce jeu avec cette configuration")
        lines += ["## Apport du graphe", "",
                  f"AUC(GNN) − AUC(forêt aléatoire), apparié par graine : **{_pm(g)}** → {verdict}.", ""]
    if r["relation_ablation_auc"]:
        lines += ["## Ablation de relations (sans réentraînement)", "",
                  "| Relation retirée à l'inférence | AUC test |", "|---|---|"]
        lines += [f"| {k} | {_pm(v)} |" for k, v in r["relation_ablation_auc"].items()]
        lines += [""]
    if r["rf_top_features"]:
        lines += ["## Caractéristiques les plus importantes (forêt aléatoire, moyenne)", "",
                  "| Caractéristique | Importance |", "|---|---|"]
        lines += [f"| {f['feature']} | {f['importance']:.4f} |" for f in r["rf_top_features"]]
        lines += [""]
    lines += ["## Limites", "",
              "- Étiquettes issues du filtre anti-spam de Yelp (bruit possible).",
              "- Scores non calibrés ; le rappel et la précision dépendent du seuil choisi.",
              "- Résultats valables pour ce jeu, ces graines et cette configuration.", ""]
    return "\n".join(lines)


def save_report(r: dict, out_dir: Path | None = None) -> tuple[Path, Path]:
    out_dir = Path(out_dir or config.ARTIFACT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    js, md = out_dir / "evaluation.json", out_dir / "EVALUATION_RESULTS.md"
    js.write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    md.write_text(render_markdown(r), encoding="utf-8")
    return js, md
