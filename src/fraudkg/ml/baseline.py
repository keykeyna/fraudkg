"""Modèles de référence (sans graphe) : régression logistique et forêt aléatoire.

Ils n'utilisent que les 32 caractéristiques propres de chaque avis ; l'écart avec le GNN
mesure donc l'apport réel de la structure du graphe.
"""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .metrics import best_threshold_f1, compute_metrics


def build_models(seed: int = 42) -> dict:
    return {
        "baseline_logreg": make_pipeline(
            StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=2000, random_state=seed)),
        "baseline_rf": RandomForestClassifier(
            n_estimators=300, class_weight="balanced_subsample", min_samples_leaf=2,
            n_jobs=-1, random_state=seed),
    }


def run_baselines(x: np.ndarray, y: np.ndarray, splits, seed: int = 42) -> dict[str, dict]:
    """Retourne, pour chaque modèle : scores (tous nœuds), métriques test/val, seuil, params."""
    tr, va, te = splits
    out = {}
    for name, model in build_models(seed).items():
        model.fit(x[tr], y[tr])
        scores = model.predict_proba(x)[:, 1]
        thr = best_threshold_f1(y[va], scores[va])           # seuil choisi sur la validation
        out[name] = {
            "scores": scores, "threshold": thr,
            "metrics": {"test": compute_metrics(y[te], scores[te], thr),
                        "val": compute_metrics(y[va], scores[va], thr)},
            "params": {"seed": seed, "model": type(model).__name__},
        }
        if hasattr(model, "feature_importances_"):
            out[name]["feature_importances"] = model.feature_importances_.tolist()
    return out
