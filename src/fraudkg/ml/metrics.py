"""Métriques adaptées à un problème déséquilibré (≈ 14,5 % de spam) et découpage reproductible."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score,
                             roc_auc_score, roc_curve)
from sklearn.model_selection import train_test_split


def make_splits(y: np.ndarray, seed: int = 42, train: float = 0.4, val: float = 0.2):
    """Découpage stratifié train / validation / test (40/20/40 par défaut, comme Dou et al.)."""
    idx = np.arange(len(y))
    idx_train, rest = train_test_split(idx, train_size=train, stratify=y, random_state=seed)
    val_frac = val / (1 - train)
    idx_val, idx_test = train_test_split(rest, train_size=val_frac, stratify=y[rest], random_state=seed)
    return np.sort(idx_train), np.sort(idx_val), np.sort(idx_test)


def best_threshold_f1(y: np.ndarray, s: np.ndarray) -> float:
    p, r, t = precision_recall_curve(y, s)
    f1 = 2 * p[:-1] * r[:-1] / np.maximum(p[:-1] + r[:-1], 1e-12)
    return float(t[int(np.argmax(f1))]) if len(t) else 0.5


def threshold_for_precision(y: np.ndarray, s: np.ndarray, target: float = 0.5) -> float | None:
    p, _, t = precision_recall_curve(y, s)
    ok = np.where(p[:-1] >= target)[0]
    return float(t[ok[0]]) if len(ok) else None


def precision_at_k(y: np.ndarray, s: np.ndarray, k: int) -> float:
    """Précision parmi les k avis les plus suspects : mesure l'utilité d'une file de revue humaine."""
    k = max(1, min(int(k), len(y)))
    top = np.argsort(-s, kind="stable")[:k]
    return float(np.asarray(y)[top].mean())


def curve_points(y: np.ndarray, s: np.ndarray, n: int = 60) -> dict:
    """Courbes ROC et précision-rappel sous-échantillonnées (pour affichage / rapport)."""
    fpr, tpr, _ = roc_curve(y, s)
    p, r, _ = precision_recall_curve(y, s)

    def thin(a, b):
        idx = np.unique(np.linspace(0, len(a) - 1, min(n, len(a))).astype(int))
        return [round(float(a[i]), 4) for i in idx], [round(float(b[i]), 4) for i in idx]
    roc_x, roc_y = thin(fpr, tpr)
    pr_x, pr_y = thin(r, p)
    return {"roc": {"fpr": roc_x, "tpr": roc_y}, "pr": {"recall": pr_x, "precision": pr_y}}


def compute_metrics(y: np.ndarray, s: np.ndarray, threshold: float) -> dict:
    pred = (s >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "auc": float(roc_auc_score(y, s)),
        "average_precision": float(average_precision_score(y, s)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "macro_f1": float(f1_score(y, pred, average="macro", zero_division=0)),
        "threshold": float(threshold),
        "precision_at_k": precision_at_k(y, s, max(1, int(y.sum()))),   # k = nombre de spams réels
        "n": int(len(y)), "n_spam": int(y.sum()),
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }
