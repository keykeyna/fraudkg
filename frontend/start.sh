#!/bin/sh
# Applique le mot de passe admin fourni par le secret ADMIN_PASSWORD de l'espace,
# garantit la présence des produits de démonstration (DP1-DP6) puis lance l'API.
python - <<'PY'
import os, secrets
from fraudkg.db import Database
from fraudkg.db.security import hash_password
from fraudkg.services.pipeline import ingest_demo

u = os.getenv("ADMIN_USER", "admin"); p = os.getenv("ADMIN_PASSWORD")
if not p or len(p) < 12:
    p = secrets.token_urlsafe(12)
    print(f"ADMIN_PASSWORD absent ou trop court : mot de passe TEMPORAIRE  {u} / {p}", flush=True)

db = Database()
db.execute("UPDATE accounts SET username=?, password_hash=? WHERE role='admin'", (u, hash_password(p)))
db.execute("DELETE FROM login_attempts")

# Garantit le catalogue de démonstration : sans cette étape, les plateformes sans
# disque persistant (Render free, HF Spaces) perdent les produits à chaque redémarrage
# et l'utilisateur obtient « Produit inconnu. » au dépôt d'avis.
n = db.one("SELECT COUNT(*) AS n FROM products WHERE id GLOB 'DP[1-6]'")["n"]
if n < 6:
    ingest_demo(db)
    print(f"Catalogue de démonstration : {6 - n} produit(s) rechargé(s).", flush=True)
PY
exec python -m fraudkg serve --host 0.0.0.0 --port "${PORT:-7860}"
