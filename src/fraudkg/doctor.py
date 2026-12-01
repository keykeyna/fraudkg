"""Diagnostic de l'installation : `python -m fraudkg doctor` (code de sortie 1 si un point bloquant)."""
from __future__ import annotations

import importlib.util as iu

from . import __version__, config
from .db import Database

REQUIRED = ("numpy", "scipy", "sklearn", "jwt")
# module → (rôle, fichier de dépendances à installer)
OPTIONAL = {"torch": ("GNN (PyTorch)", "requirements-ml.txt"),
            "rdflib": ("graphe de connaissances, SPARQL", "requirements.txt"),
            "pyshacl": ("validation SHACL", "requirements.txt"),
            "owlrl": ("raisonnement OWL-RL", "requirements.txt"),
            "fastapi": ("API web", "requirements.txt"),
            "uvicorn": ("serveur web", "requirements.txt"),
            "httpx": ("tests de l'API", "requirements.txt")}


def run_doctor(db: Database, log=print) -> int:
    blocking = 0

    def line(ok: bool | None, msg: str, hint: str = "") -> None:
        mark = {True: "OK  ", False: "ÉCHEC", None: "avis "}[ok]
        log(f"[{mark}] {msg}" + (f"\n         → {hint}" if hint and ok is not True else ""))

    log(f"fraudkg {__version__} — diagnostic\n")
    for m in REQUIRED:
        ok = iu.find_spec(m) is not None
        blocking += not ok
        line(ok, f"dépendance obligatoire : {m}", "pip install -r requirements.txt")
    for m, (what, req) in OPTIONAL.items():
        line(True if iu.find_spec(m) else None, f"module requis pour {what} : {m}",
             f"pip install -r {req}")

    line(True if config.DB_PATH.exists() else None, f"base de données : {config.DB_PATH}",
         "python -m fraudkg init-db")
    if config.DB_PATH.exists():
        v = db.schema_version()
        line(v == 2, f"version du schéma : {v} (attendue 2)", "python -m fraudkg init-db (migre automatiquement)")
    line(True if config.YELPCHI_MAT.exists() else None, f"YelpChi.mat : {config.YELPCHI_MAT}",
         "optionnel : sans lui, utilisez `python -m fraudkg demo` (données synthétiques)")
    line(True if (config.PROC_DIR / "graph_arrays.npz").exists() else None,
         "graphe de calcul préparé (load-data)", "python -m fraudkg load-data")
    line(True if config.KG_FILE.exists() else None, "graphe de connaissances construit (build-kg)",
         "python -m fraudkg build-kg")
    line(None if config.SECRET_KEY_IS_EPHEMERAL else True,
         "SECRET_KEY définie" if not config.SECRET_KEY_IS_EPHEMERAL else
         "SECRET_KEY absente : clé éphémère (les sessions sautent à chaque redémarrage)",
         "définir SECRET_KEY dans .env (valeur aléatoire longue)")
    pwd_ok = not config.ADMIN_PASSWORD or len(config.ADMIN_PASSWORD) >= config.MIN_ADMIN_PASSWORD_LEN
    blocking += not pwd_ok
    line(pwd_ok, "ADMIN_PASSWORD conforme (≥ 12 caractères) ou généré à l'initialisation",
         "choisir un mot de passe d'au moins 12 caractères dans .env")
    log("\n" + ("Des points bloquants sont à corriger." if blocking else "Aucun point bloquant."))
    return 1 if blocking else 0
