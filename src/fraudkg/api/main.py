"""API REST (FastAPI) : authentification, dépôt d'avis, alertes, explications, graphe, SPARQL."""
from __future__ import annotations

import os

import csv
import io
import json
import logging
import math
import secrets
from functools import lru_cache
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__, config
from ..data.loader import RELATION_DESC
from ..db import Database
from ..db.security import (burn_password_check, create_token, decode_token, validate_password,
                           verify_password)
from ..rules import (STATUSES, MOTIF_LABELS, ReviewContext, detect_motifs, explain_motifs,
                     score_from_motifs, status_from_score)

log = logging.getLogger("fraudkg")
Status = Literal["confirmed", "suspect", "review", "pending", "ok"]
Source = Literal["yelpchi", "synthetic", "demo", "submitted"]
Split = Literal["train", "val", "test"]

app = FastAPI(
    title="Projet 6 — Détection de faux avis (YelpChi)", version=__version__,
    description="API du graphe de connaissances, du GNN et des alertes. Authentification par jeton "
                "Bearer (POST /api/auth/login). Les routes d'administration exigent le rôle admin.")
db = Database()
bearer = HTTPBearer(auto_error=False)

if config.SECRET_KEY_IS_EPHEMERAL:
    log.warning("SECRET_KEY non définie : clé éphémère, les sessions seront invalidées au "
                "redémarrage. Définissez SECRET_KEY dans .env pour un usage réel.")

_CSP = ("default-src 'self'; script-src 'self' https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
_EMBED = os.getenv("ALLOW_EMBED_HF") == "1"          # Hugging Face affiche l'app dans un iframe
if _EMBED:
    _CSP = _CSP.replace("frame-ancestors 'none'", "frame-ancestors https://huggingface.co https://*.huggingface.co")
_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")     # Swagger/ReDoc chargent leurs propres scripts


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    if not _EMBED:
        resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    if not request.url.path.startswith(_DOC_PATHS):
        resp.headers.setdefault("Content-Security-Policy", _CSP)
    if request.url.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def _client_ip(request: Request) -> str:
    """Adresse du client. Derrière un reverse proxy, c'est celle du proxy (voir README)."""
    return request.client.host if request.client else ""

# Valeurs publiées (Dou et al., CIKM 2020, YelpChi @ 40 % train) — références de comparaison
PUBLISHED = {
    "GCN": {"auc": 0.5247, "recall": 0.5081}, "GAT": {"auc": 0.5624, "recall": 0.5452},
    "GraphSAGE": {"auc": 0.5400, "recall": 0.5286}, "CARE-GNN": {"auc": 0.7570, "recall": 0.7192},
    "_source": "Dou et al., CIKM 2020, arXiv:2008.08692",
}


# ----------------------------------------------------------------- sécurité
def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict:
    claims = decode_token(cred.credentials) if cred else None
    if not claims:
        raise HTTPException(401, "Authentification requise ou jeton expiré.")
    return claims


def admin_only(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "admin":
        raise HTTPException(403, "Réservé à l'administrateur.")
    return user


# ------------------------------------------------------------------ schémas
class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)


class NewReview(BaseModel):
    product_id: str = Field(max_length=64)
    stars: int = Field(ge=1, le=5)
    text: str = Field(min_length=5, max_length=3000)


class LoginCredentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class StatusUpdate(BaseModel):
    status: Status


class SparqlRequest(BaseModel):
    query: str = Field(min_length=5, max_length=5000)


# --------------------------------------------------------------------- auth
@app.get("/api/health", tags=["système"])
def health():
    ok = db.ping()
    body = {"status": "ok" if ok else "degraded", "version": __version__,
            "database": "ok" if ok else "inaccessible", "schema_version": db.schema_version() if ok else None}
    return JSONResponse(body, status_code=200 if ok else 503)


@app.post("/api/auth/register", status_code=201, tags=["authentification"])
def register(c: Credentials):
    problem = validate_password(c.password, c.username)
    if problem:
        raise HTTPException(422, problem)
    try:
        db.create_account(c.username, c.password, "user")
    except ValueError as e:
        raise HTTPException(409, str(e))
    db.audit(c.username, "register")
    return {"ok": True}


@app.post("/api/auth/login", tags=["authentification"])
def login(c: LoginCredentials, request: Request):
    ip = _client_ip(request)
    wait = db.login_lock_seconds(c.username, ip)
    if wait:
        db.audit(c.username, "login_locked", None, {"ip": ip, "retry_after_s": wait})
        raise HTTPException(429, f"Trop de tentatives échouées. Réessayez dans {math.ceil(wait / 60)} min.",
                            headers={"Retry-After": str(wait)})
    acc = db.get_account(c.username)
    ok = bool(acc) and verify_password(c.password, acc["password_hash"])
    if not acc:
        burn_password_check(c.password)       # même durée de calcul : pas d'énumération de comptes
    db.record_login(c.username, ip, ok)
    if not ok:
        db.audit(c.username, "login_failed", None, {"ip": ip})
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    return {"token": create_token(acc["username"], acc["role"], acc["id"]),
            "username": acc["username"], "role": acc["role"]}


# --------------------------------------------------------------------- avis
def _catalog() -> list[dict]:
    """Produits proposables au dépôt d'avis (catalogue de démonstration + produits déjà notés par les utilisateurs)."""
    rows = db.query("SELECT id, name, category, city, photo FROM products WHERE id IN "
                    "(SELECT DISTINCT product_id FROM reviews WHERE source IN ('demo','submitted')) "
                    "ORDER BY name")
    for r in rows:      # photo absente en base (ancienne base) : on la déduit de l'identifiant DP1 -> P1.jpg
        if not r.get("photo") and str(r["id"]).startswith("DP"):
            r["photo"] = f"/img/products/{r['id'][1:]}.jpg"
    return rows


def _resolve_product(pid: str) -> str | None:
    """Accepte « DP1 », « D1 » ou l'ancien identifiant « P1 » (sans préfixe)."""
    for cand in (pid, "DP" + pid, "D" + pid):
        if db.one("SELECT 1 AS ok FROM products WHERE id = ?", (cand,)):
            return cand
    return None


@app.on_event("startup")
def _ensure_catalog() -> None:
    """Auto-réparation : si la base n'a aucun produit de démonstration, on le recharge."""
    try:
        if not _catalog():
            from ..services.pipeline import ingest_demo
            ingest_demo(db)
            db.init()
            log.warning("Catalogue de produits vide : produits de démonstration rechargés.")
    except Exception:   # ne jamais empêcher le démarrage
        log.exception("Impossible de vérifier le catalogue de produits.")


@app.get("/api/products")
def products(_: dict = Depends(current_user)):
    return _catalog()


@app.post("/api/reviews", status_code=201)
def submit_review(r: NewReview, user: dict = Depends(current_user)):
    pid = _resolve_product(r.product_id)
    if not pid:
        raise HTTPException(404, "Produit inconnu. Rechargez la page et choisissez un produit dans la liste.")
    r.product_id = pid
    reviewer_id = f"A{user['uid']}"
    db.execute("INSERT OR IGNORE INTO reviewers(id, name, n_reviews) VALUES (?,?,0)",
               (reviewer_id, user["sub"]))
    ctx = ReviewContext(**db.user_context(user["sub"], r.product_id))
    motifs = detect_motifs(r.text, r.stars, ctx)
    score = score_from_motifs(motifs)
    rid = "S" + secrets.token_hex(4)
    auto = status_from_score(score, len(motifs))
    db.insert_reviews([{
        "id": rid, "source": "submitted", "reviewer_id": reviewer_id, "author_account": user["uid"],
        "product_id": r.product_id, "stars": r.stars, "text": r.text, "rules_score": score,
        "score": score, "auto_status": auto,
        "status": auto, "motifs": motifs}])   # publié tout de suite, sans validation admin
    db.execute("UPDATE reviewers SET n_reviews = n_reviews + 1 WHERE id = ?", (reviewer_id,))
    db.audit(user["sub"], "submit_review", rid, {"score": score, "motifs": motifs})
    return _review_detail(rid)


@app.get("/api/reviews/mine")
def my_reviews(user: dict = Depends(current_user)):
    rows, total = db.list_reviews(author_account=user["uid"], limit=200)
    return {"total": total, "items": rows}


@app.get("/api/reviews", tags=["avis"])
def list_reviews(status: Status | None = None, source: Source | None = None, split: Split | None = None,
                 min_score: float = Query(0, ge=0, le=1), search: str | None = Query(None, max_length=100),
                 limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0),
                 _: dict = Depends(admin_only)):
    rows, total = db.list_reviews(status=status, source=source, split=split, min_score=min_score,
                                  search=search, limit=limit, offset=offset)
    return {"total": total, "items": rows}


def _csv_safe(v):
    """Neutralise l'injection de formules dans Excel/LibreOffice (cellule commençant par = + - @)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


@app.get("/api/reviews/export.csv", tags=["avis"])
def export_reviews(status: Status | None = None, source: Source | None = None, split: Split | None = None,
                   min_score: float = Query(0, ge=0, le=1), user: dict = Depends(admin_only)):
    """Export CSV des avis filtrés (plafonné à 100 000 lignes), journalisé."""
    rows = db.export_rows(status=status, source=source, split=split, min_score=min_score)
    cols = ["id", "source", "split", "status", "auto_status", "admin_status", "score", "gnn_score",
            "baseline_score", "rules_score", "label", "stars", "reviewer_name", "product_name", "motifs", "text"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    for r in rows:
        r = {**r, "motifs": ";".join(r["motifs"])}
        w.writerow([_csv_safe(r.get(c)) for c in cols])
    db.audit(user["sub"], "export_csv", None, {"rows": len(rows), "status": status, "split": split})
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="avis.csv"'})


def _review_detail(review_id: str) -> dict:
    r = db.get_review(review_id)
    if not r:
        raise HTTPException(404, "Avis introuvable.")
    # Un score GNN/référence sur la partition « train » a été calculé sur un avis vu à l'entraînement.
    r["score_is_in_sample"] = r.get("split") == "train"
    r["explanation"] = {
        "motifs": explain_motifs(r["motifs"]),
        "models": db.get_explanations(review_id),
        "scores": {"rules": r["rules_score"], "gnn": r["gnn_score"], "baseline": r["baseline_score"]},
    }
    return r


@app.get("/api/reviews/{review_id}")
def review_detail(review_id: str, user: dict = Depends(current_user)):
    r = _review_detail(review_id)
    if user["role"] != "admin" and r["author_account"] != user["uid"]:
        raise HTTPException(403, "Accès refusé.")
    return r


@app.patch("/api/reviews/{review_id}/status")
def update_status(review_id: str, body: StatusUpdate, user: dict = Depends(admin_only)):
    try:
        db.set_admin_status(review_id, body.status, user["sub"])
    except KeyError:
        raise HTTPException(404, "Avis introuvable.")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return _review_detail(review_id)


# ------------------------------------------------- tableau de bord / modèles
@app.get("/api/statuses")
def statuses():
    return {k: {"label": v[0], "criteria": v[1]} for k, v in STATUSES.items()} | {
        "_motifs": MOTIF_LABELS}


@app.get("/api/stats")
def stats(_: dict = Depends(admin_only)):
    return db.stats()


@app.get("/api/models")
def models(_: dict = Depends(admin_only)):
    return {"runs": db.latest_runs(), "dataset": db.latest_dataset(), "published": PUBLISHED}


@app.get("/api/evaluation", tags=["modèles"])
def evaluation(_: dict = Depends(admin_only)):
    """Résultats de `python -m fraudkg evaluate` (moyenne ± écart-type sur plusieurs graines)."""
    p = config.ARTIFACT_DIR / "evaluation.json"
    if not p.exists():
        raise HTTPException(404, "Aucune évaluation multi-graines : lancez `python -m fraudkg evaluate`.")
    return json.loads(p.read_text(encoding="utf-8"))


@app.get("/api/audit")
def audit(limit: int = Query(100, le=500), _: dict = Depends(admin_only)):
    return db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))


# ------------------------------------------------------------------- graphe
@lru_cache(maxsize=1)
def _compute_graph():
    from ..services.pipeline import load_graph
    return load_graph()


@app.get("/api/graph/{review_id}")
def ego_graph(review_id: str, per_relation: int = Query(6, ge=1, le=20), _: dict = Depends(admin_only)):
    """Sous-graphe centré sur un avis : auteur, produit, avis voisins (relations du GNN)."""
    r = db.get_review(review_id)
    if not r:
        raise HTTPException(404, "Avis introuvable.")
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def add_review(row: dict):
        nodes.setdefault(f"review/{row['id']}", {
            "id": f"review/{row['id']}", "kind": "review", "label": row["id"],
            "status": row["status"], "score": row["score"]})

    add_review(r)
    if r["reviewer_id"]:
        nodes[f"user/{r['reviewer_id']}"] = {"id": f"user/{r['reviewer_id']}", "kind": "user",
                                             "label": r["reviewer_name"] or r["reviewer_id"]}
        edges.append({"source": f"review/{r['id']}", "target": f"user/{r['reviewer_id']}", "relation": "writtenBy"})
    if r["product_id"]:
        nodes[f"product/{r['product_id']}"] = {"id": f"product/{r['product_id']}", "kind": "product",
                                               "label": r["product_name"] or r["product_id"]}
        edges.append({"source": f"review/{r['id']}", "target": f"product/{r['product_id']}", "relation": "about"})
    for col, kind in (("reviewer_id", "user"), ("product_id", "product")):
        if r[col]:
            for s in db.query(f"SELECT id, status, score, reviewer_id, product_id FROM reviews "
                              f"WHERE {col} = ? AND id != ? ORDER BY COALESCE(score,0) DESC LIMIT ?",
                              (r[col], review_id, per_relation)):
                add_review(s)
                edges.append({"source": f"review/{s['id']}", "target": f"{kind}/{r[col]}",
                              "relation": "writtenBy" if kind == "user" else "about"})
    if r["node_idx"] is not None:
        try:
            gd = _compute_graph()
        except FileNotFoundError:
            gd = None
        if gd is not None:
            for rel, adj in gd.relations.items():
                nb = adj.indices[adj.indptr[r["node_idx"]]:adj.indptr[r["node_idx"] + 1]][:per_relation]
                for n in nb:
                    s = db.one("SELECT id, status, score FROM reviews WHERE node_idx = ?", (int(n),))
                    if s:
                        add_review(s)
                        edges.append({"source": f"review/{r['id']}", "target": f"review/{s['id']}",
                                      "relation": rel})
    return {"center": f"review/{review_id}", "nodes": list(nodes.values()), "edges": edges,
            "relations": RELATION_DESC}


# ------------------------------------------------------------ SPARQL / KG
@app.get("/api/sparql/samples")
def sparql_samples(_: dict = Depends(admin_only)):
    from ..kg.queries import SAMPLE_QUERIES
    return SAMPLE_QUERIES


@app.post("/api/sparql")
def sparql(body: SparqlRequest, user: dict = Depends(admin_only)):
    from ..kg import endpoint
    try:
        res = endpoint.run_query(body.query)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except FileNotFoundError as e:
        raise HTTPException(503, str(e))
    db.audit(user["sub"], "sparql", None, {"query": body.query[:300]})
    return res


@app.get("/api/ontology", response_class=PlainTextResponse)
def ontology(_: dict = Depends(admin_only)):
    return (config.ONTOLOGY_DIR / "yelpchi.ttl").read_text(encoding="utf-8")


@app.get("/api/kg/report")
def kg_report(_: dict = Depends(admin_only)):
    p = config.KG_DIR / "kg_report.json"
    if not p.exists():
        raise HTTPException(404, "Aucun rapport : lancez `build-kg`.")
    return json.loads(p.read_text())


# ----------------------------------------------------------------- frontend
if config.FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
