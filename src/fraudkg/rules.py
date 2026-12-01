"""Moteur symbolique : détection de motifs frauduleux et statut (porté de la maquette HTML).

Chaque motif est explicable : il a un code, un libellé et un poids. Le score de règles est
la somme bornée des poids ; il sert (i) à scorer les avis soumis (hors graphe GNN) et
(ii) à justifier une alerte auprès de l'administrateur.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import config

MOTIF_LABELS = {
    "caps_excess": "Majuscules excessives",
    "exclamation_excess": "Points d'exclamation excessifs",
    "repetition": "Répétitions de mots",
    "extreme_rating": "Note extrême (1 ou 5)",
    "same_user_window": "Auteur déjà actif (multi-avis)",
    "same_product": "Produit déjà très commenté",
    "burst": "Pic d'avis sur le produit (24 h)",
}
MOTIF_WEIGHTS = {
    "caps_excess": 0.22, "repetition": 0.25, "exclamation_excess": 0.18,
    "extreme_rating": 0.10, "same_user_window": 0.18, "same_product": 0.15, "burst": 0.18,
}
BASE_SCORE = 0.05

STATUSES = {
    "confirmed": ("Frauduleux", "score ≥ 0,80 ET ≥ 3 motifs (auto), ou statut forcé par l'admin"),
    "suspect": ("Suspect", "0,30 ≤ score < 0,80 (auto), ou statut forcé par l'admin"),
    "review": ("En révision", "avis marqué pour vérification humaine par l'admin"),
    "pending": ("En attente", "avis soumis, pas encore revu par l'admin"),
    "ok": ("Légitime", "score < 0,30 (auto), ou statut forcé par l'admin"),
}


@dataclass(frozen=True)
class ReviewContext:
    """Contexte tiré de la base pour un nouvel avis (avant son insertion)."""
    user_prev: int = 0            # avis déjà déposés par le même auteur
    product_prev: int = 0         # avis déjà reçus par le produit
    product_recent_24h: int = 0   # avis reçus par le produit sur les dernières 24 h


def detect_motifs(text: str, stars: int | None, ctx: ReviewContext = ReviewContext()) -> list[str]:
    t = (text or "").strip()
    letters = re.findall(r"[A-Za-zÀ-ÿ]", t)
    upper = re.findall(r"[A-ZÀ-Þ]", t)
    caps_ratio = len(upper) / len(letters) if letters else 0.0
    words = re.findall(r"\w+", t.lower())
    rep_ratio = 1 - len(set(words)) / len(words) if words else 0.0

    motifs: list[str] = []
    if caps_ratio > 0.4 and len(letters) > 8:
        motifs.append("caps_excess")
    if t.count("!") >= 3:
        motifs.append("exclamation_excess")
    if rep_ratio > 0.3 and len(words) >= 4:
        motifs.append("repetition")
    if stars in (1, 5):
        motifs.append("extreme_rating")
    if ctx.user_prev >= 2:
        motifs.append("same_user_window")
    if ctx.product_prev >= 3:
        motifs.append("same_product")
    if ctx.product_recent_24h >= 3:
        motifs.append("burst")
    return motifs


def score_from_motifs(motifs: list[str]) -> float:
    return round(min(0.99, BASE_SCORE + sum(MOTIF_WEIGHTS.get(m, 0.0) for m in motifs)), 4)


def status_from_score(score: float, n_motifs: int | None = None) -> str:
    """Statut automatique. `n_motifs=None` : pas de motifs disponibles (score GNN seul)."""
    if score >= config.THRESH_CONFIRMED and (n_motifs is None or n_motifs >= 3):
        return "confirmed"
    if score >= config.THRESH_SUSPECT:
        return "suspect"
    return "ok"


def explain_motifs(motifs: list[str]) -> list[dict]:
    """Liste ordonnée des motifs avec leur contribution au score (pour l'interface)."""
    out = [{"code": m, "label": MOTIF_LABELS.get(m, m), "weight": MOTIF_WEIGHTS.get(m, 0.0)}
           for m in motifs]
    return sorted(out, key=lambda d: -d["weight"])
