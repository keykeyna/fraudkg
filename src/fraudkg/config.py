"""Configuration centrale (variables d'environnement avec valeurs par défaut sûres)."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(os.getenv("FRAUDKG_HOME", Path(__file__).resolve().parents[2]))
DATA_DIR = Path(os.getenv("FRAUDKG_DATA", ROOT / "data"))
RAW_DIR = DATA_DIR / "raw"
PROC_DIR = DATA_DIR / "processed"
ARTIFACT_DIR = DATA_DIR / "artifacts"
KG_DIR = DATA_DIR / "kg"
ONTOLOGY_DIR = ROOT / "ontology"
FRONTEND_DIR = ROOT / "frontend"

DB_PATH = Path(os.getenv("FRAUDKG_DB", DATA_DIR / "fraud.db"))
YELPCHI_MAT = Path(os.getenv("YELPCHI_MAT", RAW_DIR / "YelpChi.mat"))

# --- Sécurité -------------------------------------------------------------
# En production, définir SECRET_KEY ; sinon une clé éphémère est générée
# (les jetons deviennent invalides à chaque redémarrage).
_ENV_SECRET = os.getenv("SECRET_KEY")
SECRET_KEY = _ENV_SECRET or secrets.token_urlsafe(32)
SECRET_KEY_IS_EPHEMERAL = not _ENV_SECRET
TOKEN_TTL_MIN = int(os.getenv("TOKEN_TTL_MIN", "120"))
ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")  # si absent : généré à l'init
# Limitation des tentatives de connexion (par couple identifiant+IP, et par IP seule)
LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
LOGIN_MAX_FAILURES_PER_IP = int(os.getenv("LOGIN_MAX_FAILURES_PER_IP", "30"))
LOGIN_LOCK_MIN = int(os.getenv("LOGIN_LOCK_MIN", "15"))
MIN_PASSWORD_LEN = 8
MIN_ADMIN_PASSWORD_LEN = 12

# --- Graphe de connaissances / SPARQL ------------------------------------
FUSEKI_URL = os.getenv("FUSEKI_URL")  # ex. http://fuseki:3030/yelpchi
KG_FILE = KG_DIR / "kg.ttl"
YLP_NS = "http://projet6.fr/yelpchi#"
SPARQL_MAX_ROWS = int(os.getenv("SPARQL_MAX_ROWS", "500"))

# --- Seuils des règles symboliques (hérités de la maquette HTML) ----------
THRESH_CONFIRMED = 0.80
THRESH_SUSPECT = 0.30

for _d in (DATA_DIR, RAW_DIR, PROC_DIR, ARTIFACT_DIR, KG_DIR):
    _d.mkdir(parents=True, exist_ok=True)
