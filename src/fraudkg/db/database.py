"""Couche d'accès SQLite (bibliothèque standard) — requêtes paramétrées uniquement.

SQLite est le choix par défaut (zéro infrastructure, fichier versionnable) ;
le schéma est en SQL standard et se porte directement vers PostgreSQL.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence

from .. import config
from .security import hash_password

SCHEMA = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 2          # 1 : version initiale ; 2 : reviews.split + login_attempts
VALID_STATUS = {"confirmed", "suspect", "review", "pending", "ok"}
VALID_SPLITS = {"train", "val", "test"}


class Database:
    def __init__(self, path: Path | str | None = None):
        self.path = str(path or config.DB_PATH)

    # ------------------------------------------------------------ connexion
    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.path, timeout=30)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        con.execute("PRAGMA busy_timeout = 30000")
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def init(self) -> None:
        """Crée le schéma (idempotent) puis applique les migrations jusqu'à SCHEMA_VERSION."""
        with self.connect() as con:
            con.executescript(SCHEMA.read_text(encoding="utf-8"))
            self._migrate(con)
        # WAL : lecteurs et écrivain ne se bloquent plus (persistant dans le fichier).
        con = sqlite3.connect(self.path)
        try:
            con.execute("PRAGMA journal_mode = WAL")
        finally:
            con.close()

    @staticmethod
    def _migrate(con: sqlite3.Connection) -> None:
        version = con.execute("PRAGMA user_version").fetchone()[0]
        cols = {r[1] for r in con.execute("PRAGMA table_info(reviews)")}
        if "split" not in cols:                         # base créée avec le schéma v1
            con.execute("ALTER TABLE reviews ADD COLUMN split TEXT "
                        "CHECK (split IS NULL OR split IN ('train','val','test'))")
        con.execute("CREATE INDEX IF NOT EXISTS ix_reviews_split ON reviews(split)")
        pcols = {r[1] for r in con.execute("PRAGMA table_info(products)")}
        if "photo" not in pcols:                        # base créée avant l'ajout des photos
            con.execute("ALTER TABLE products ADD COLUMN photo TEXT")
        # Photos réelles (.jpg) : remplit les vides ET remplace les anciennes images .svg
        con.execute("UPDATE products SET photo = '/img/products/' || substr(id, 2) || '.jpg' "
                    "WHERE id GLOB 'DP[1-6]' AND (photo IS NULL OR photo = '' "
                    "OR photo LIKE '/img/products/%.svg')")
        # Les avis encore « pending » prennent le statut calculé par le modèle
        con.execute("UPDATE reviews SET status = COALESCE(auto_status, 'ok') WHERE status = 'pending'")
        if version < SCHEMA_VERSION:
            con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def schema_version(self) -> int:
        with self.connect() as con:
            return con.execute("PRAGMA user_version").fetchone()[0]

    def ping(self) -> bool:
        try:
            return self.one("SELECT 1 AS ok") == {"ok": 1}
        except sqlite3.Error:
            return False

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict]:
        with self.connect() as con:
            return [dict(r) for r in con.execute(sql, params).fetchall()]

    def one(self, sql: str, params: Sequence[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self.connect() as con:
            cur = con.execute(sql, params)
            return cur.lastrowid or 0

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> None:
        with self.connect() as con:
            con.executemany(sql, rows)

    # -------------------------------------------------------------- comptes
    def create_account(self, username: str, password: str, role: str = "user") -> int:
        if role not in ("admin", "user"):
            raise ValueError("rôle invalide")
        try:
            return self.execute(
                "INSERT INTO accounts(username, password_hash, role) VALUES (?,?,?)",
                (username, hash_password(password), role))
        except sqlite3.IntegrityError as e:
            raise ValueError("nom d'utilisateur déjà pris") from e

    def get_account(self, username: str) -> dict | None:
        return self.one("SELECT * FROM accounts WHERE username = ?", (username,))

    # ---------------------------------------------------------------- audit
    def audit(self, actor: str | None, action: str, target: str | None = None,
              details: dict | None = None) -> None:
        self.execute("INSERT INTO audit_log(actor, action, target, details) VALUES (?,?,?,?)",
                     (actor, action, target, json.dumps(details or {}, ensure_ascii=False)))

    # ---------------------------------------------------------------- avis
    def insert_reviews(self, rows: Iterable[dict]) -> None:
        cols = ["id", "node_idx", "source", "reviewer_id", "author_account", "product_id",
                "stars", "text", "label", "rules_score", "gnn_score", "baseline_score",
                "score", "auto_status", "status", "admin_status", "motifs", "split"]
        sql = f"INSERT OR REPLACE INTO reviews({','.join(cols)}) VALUES ({','.join('?'*len(cols))})"
        data = []
        for r in rows:
            r = {**{c: None for c in cols}, "status": "ok", "motifs": "[]", **r}
            if not isinstance(r["motifs"], str):
                r["motifs"] = json.dumps(r["motifs"])
            data.append([r[c] for c in cols])
        self.executemany(sql, data)

    def get_review(self, review_id: str) -> dict | None:
        r = self.one("""SELECT r.*, p.name AS product_name, p.photo AS product_photo,
                        p.category AS product_category, p.city AS product_city, rv.name AS reviewer_name
                        FROM reviews r LEFT JOIN products p ON p.id = r.product_id
                        LEFT JOIN reviewers rv ON rv.id = r.reviewer_id
                        WHERE r.id = ?""", (review_id,))
        if r:
            r["motifs"] = json.loads(r["motifs"] or "[]")
        return r

    def list_reviews(self, *, status: str | None = None, source: str | None = None,
                     min_score: float = 0.0, search: str | None = None,
                     author_account: int | None = None, split: str | None = None,
                     limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
        where, params = ["1=1"], []
        if status:
            where.append("r.status = ?"); params.append(status)
        if split:
            where.append("r.split = ?"); params.append(split)
        if source:
            where.append("r.source = ?"); params.append(source)
        if min_score:
            where.append("COALESCE(r.score,0) >= ?"); params.append(min_score)
        if author_account is not None:
            where.append("r.author_account = ?"); params.append(author_account)
        if search:
            like = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(r.id LIKE ? ESCAPE '\\' OR r.text LIKE ? ESCAPE '\\' "
                         "OR rv.name LIKE ? ESCAPE '\\' OR p.name LIKE ? ESCAPE '\\')")
            params += [like] * 4
        clause = " AND ".join(where)
        base = ("FROM reviews r LEFT JOIN products p ON p.id = r.product_id "
                f"LEFT JOIN reviewers rv ON rv.id = r.reviewer_id WHERE {clause}")
        total = self.one(f"SELECT COUNT(*) AS n {base}", params)["n"]
        limit = max(1, min(int(limit), 500))
        rows = self.query(
            f"SELECT r.id, r.source, r.stars, r.text, r.score, r.gnn_score, r.baseline_score, "
            f"r.rules_score, r.status, r.admin_status, r.auto_status, r.motifs, r.created_at, "
            f"r.label, r.split, p.name AS product_name, p.photo AS product_photo, "
            f"rv.name AS reviewer_name {base} "
            f"ORDER BY COALESCE(r.score,0) DESC LIMIT ? OFFSET ?", params + [limit, int(offset)])
        for r in rows:
            r["motifs"] = json.loads(r["motifs"] or "[]")
        return rows, total

    def set_admin_status(self, review_id: str, status: str, actor: str) -> dict:
        if status not in VALID_STATUS:
            raise ValueError("statut invalide")
        r = self.get_review(review_id)
        if not r:
            raise KeyError(review_id)
        if status == "pending":      # retour à l'état « non revu »
            new = r["auto_status"] or "ok"
            self.execute("UPDATE reviews SET admin_status=NULL, status=? WHERE id=?", (new, review_id))
        else:
            self.execute("UPDATE reviews SET admin_status=?, status=? WHERE id=?",
                         (status, status, review_id))
        self.audit(actor, "set_status", review_id, {"from": r["status"], "to": status})
        return self.get_review(review_id)

    def user_context(self, reviewer_name: str, product_id: str) -> dict:
        """Contexte d'un nouvel avis : historique de l'auteur et du produit."""
        # Seuls les avis « humains » (démo + soumis) alimentent le contexte : les nœuds du
        # dataset ont été ingérés d'un coup et ne reflètent pas une activité récente.
        src = "r.source IN ('demo','submitted')"
        u = self.one(f"SELECT COUNT(*) n FROM reviews r JOIN reviewers rv ON rv.id=r.reviewer_id "
                     f"WHERE rv.name = ? AND {src}", (reviewer_name,))["n"]
        p = self.one(f"SELECT COUNT(*) n FROM reviews r WHERE r.product_id = ? AND {src}",
                     (product_id,))["n"]
        p24 = self.one(f"SELECT COUNT(*) n FROM reviews r WHERE r.product_id = ? AND {src} "
                       f"AND r.created_at >= datetime('now','-1 day')", (product_id,))["n"]
        return {"user_prev": u, "product_prev": p, "product_recent_24h": p24}

    # ---------------------------------------------------------- statistiques
    def stats(self) -> dict:
        by_status = {r["status"]: r["n"] for r in
                     self.query("SELECT status, COUNT(*) n FROM reviews GROUP BY status")}
        by_source = {r["source"]: r["n"] for r in
                     self.query("SELECT source, COUNT(*) n FROM reviews GROUP BY source")}
        by_split = {(r["split"] or "none"): r["n"] for r in
                    self.query("SELECT split, COUNT(*) n FROM reviews GROUP BY split")}
        alerts_by_split = {(r["split"] or "none"): r["n"] for r in self.query(
            "SELECT split, COUNT(*) n FROM reviews WHERE status IN ('confirmed','suspect') "
            "GROUP BY split")}
        total = sum(by_status.values())
        top_users = self.query(
            "SELECT rv.id, rv.name, COUNT(*) AS n_alerts FROM reviews r "
            "JOIN reviewers rv ON rv.id=r.reviewer_id WHERE r.status IN ('confirmed','suspect') "
            "GROUP BY rv.id ORDER BY n_alerts DESC LIMIT 10")
        top_products = self.query(
            "SELECT p.id, p.name, COUNT(*) AS n_alerts FROM reviews r "
            "JOIN products p ON p.id=r.product_id WHERE r.status IN ('confirmed','suspect') "
            "GROUP BY p.id ORDER BY n_alerts DESC LIMIT 10")
        return {"total": total, "by_status": by_status, "by_source": by_source,
                "by_split": by_split, "alerts_by_split": alerts_by_split,
                "top_users": top_users, "top_products": top_products}

    # ------------------------------------------------- partition train/val/test
    def set_splits(self, splits: dict[str, Iterable[int]]) -> int:
        """Enregistre la partition utilisée à l'entraînement pour les nœuds du dataset."""
        rows = []
        for name, idx in splits.items():
            if name not in VALID_SPLITS:
                raise ValueError(f"partition invalide : {name}")
            rows.extend((name, int(i)) for i in idx)
        self.executemany("UPDATE reviews SET split = ? WHERE node_idx = ? "
                         "AND source IN ('yelpchi','synthetic')", rows)
        return len(rows)

    def export_rows(self, *, status: str | None = None, source: str | None = None,
                    split: str | None = None, min_score: float = 0.0,
                    limit: int = 100_000) -> list[dict]:
        rows, _ = self.list_reviews(status=status, source=source, split=split,
                                    min_score=min_score, limit=500)
        out, offset = list(rows), 500
        while len(rows) == 500 and len(out) < limit:
            rows, _ = self.list_reviews(status=status, source=source, split=split,
                                        min_score=min_score, limit=500, offset=offset)
            out.extend(rows); offset += 500
        return out[:limit]

    # ------------------------------------- limitation des tentatives de connexion
    def record_login(self, username: str, ip: str, success: bool) -> None:
        with self.connect() as con:
            con.execute("INSERT INTO login_attempts(username, ip, success) VALUES (?,?,?)",
                        (username, ip or "", int(success)))
            if success:     # une connexion réussie remet le compteur à zéro pour ce couple
                con.execute("DELETE FROM login_attempts WHERE username = ? AND ip = ? "
                            "AND success = 0", (username, ip or ""))
            con.execute("DELETE FROM login_attempts WHERE ts < datetime('now','-7 day')")

    def login_lock_seconds(self, username: str, ip: str) -> int:
        """Secondes restantes de verrouillage (0 = autorisé).

        Deux garde-fous : trop d'échecs pour (identifiant, IP) — un tiers ne peut donc pas
        verrouiller le compte d'un autre depuis une autre adresse — ou trop d'échecs depuis
        une même IP, tous identifiants confondus (bourrage d'identifiants).
        """
        window = f"-{int(config.LOGIN_LOCK_MIN)} minutes"
        for sql, params, limit in (
                ("SELECT COUNT(*) n, MIN(ts) first_ts FROM login_attempts WHERE success = 0 "
                 "AND username = ? AND ip = ? AND ts >= datetime('now', ?)",
                 (username, ip or "", window), config.LOGIN_MAX_FAILURES),
                ("SELECT COUNT(*) n, MIN(ts) first_ts FROM login_attempts WHERE success = 0 "
                 "AND ip = ? AND ts >= datetime('now', ?)",
                 (ip or "", window), config.LOGIN_MAX_FAILURES_PER_IP)):
            r = self.one(sql, params)
            if r and r["n"] >= limit:
                left = self.one("SELECT CAST((julianday(?) * 86400 + ? - julianday('now') * 86400)"
                                " AS INTEGER) AS s", (r["first_ts"], config.LOGIN_LOCK_MIN * 60))
                return max(1, int(left["s"] or 1))
        return 0

    # ------------------------------------------------- jeux de données / ML
    def add_dataset(self, **kw) -> int:
        cols = ["name", "version", "source_url", "license", "sha256", "n_nodes", "n_edges",
                "n_spam", "is_synthetic", "limits"]
        return self.execute(
            f"INSERT INTO dataset_meta({','.join(cols)}) VALUES ({','.join('?'*len(cols))})",
            [kw.get(c) for c in cols])

    def latest_dataset(self) -> dict | None:
        return self.one("SELECT * FROM dataset_meta ORDER BY id DESC LIMIT 1")

    def add_model_run(self, name: str, kind: str, metrics: dict, *, dataset_id: int | None,
                      params: dict | None = None, confusion: dict | None = None,
                      history: dict | None = None) -> int:
        return self.execute(
            "INSERT INTO model_runs(name, kind, dataset_id, params, metrics, confusion, history) "
            "VALUES (?,?,?,?,?,?,?)",
            (name, kind, dataset_id, json.dumps(params or {}), json.dumps(metrics),
             json.dumps(confusion or {}), json.dumps(history or {})))

    def latest_runs(self) -> list[dict]:
        rows = self.query("SELECT * FROM model_runs WHERE id IN "
                          "(SELECT MAX(id) FROM model_runs GROUP BY name) ORDER BY name")
        for r in rows:
            for k in ("params", "metrics", "confusion", "history"):
                r[k] = json.loads(r[k] or "{}")
        return rows

    def save_explanations(self, model: str, items: dict[str, dict]) -> None:
        self.executemany("INSERT OR REPLACE INTO explanations(review_id, model, payload) VALUES (?,?,?)",
                         [(rid, model, json.dumps(p, ensure_ascii=False)) for rid, p in items.items()])

    def get_explanations(self, review_id: str) -> dict[str, dict]:
        return {r["model"]: json.loads(r["payload"]) for r in
                self.query("SELECT model, payload FROM explanations WHERE review_id=?", (review_id,))}

    def bootstrap_admin(self) -> str | None:
        """Crée le compte admin s'il n'existe pas. Retourne le mot de passe généré, le cas échéant."""
        import secrets
        if self.get_account(config.ADMIN_USER):
            return None
        if config.ADMIN_PASSWORD and len(config.ADMIN_PASSWORD) < config.MIN_ADMIN_PASSWORD_LEN:
            raise ValueError(f"ADMIN_PASSWORD trop court (minimum {config.MIN_ADMIN_PASSWORD_LEN} "
                             "caractères) : corrigez le fichier .env.")
        pwd = config.ADMIN_PASSWORD or secrets.token_urlsafe(12)
        self.create_account(config.ADMIN_USER, pwd, "admin")
        return None if config.ADMIN_PASSWORD else pwd
