#!/bin/sh
# Applique le mot de passe admin fourni par le secret ADMIN_PASSWORD de l'espace, puis lance l'API.
python - <<'PY'
import os, secrets
from fraudkg.db import Database
from fraudkg.db.security import hash_password
u = os.getenv("ADMIN_USER", "admin"); p = os.getenv("ADMIN_PASSWORD")
if not p or len(p) < 12:
    p = secrets.token_urlsafe(12)
    print(f"ADMIN_PASSWORD absent ou trop court : mot de passe TEMPORAIRE  {u} / {p}", flush=True)
db = Database()
db.execute("UPDATE accounts SET username=?, password_hash=? WHERE role='admin'", (u, hash_password(p)))
db.execute("DELETE FROM login_attempts")
PY
exec python -m fraudkg serve --host 0.0.0.0 --port "${PORT:-7860}"
