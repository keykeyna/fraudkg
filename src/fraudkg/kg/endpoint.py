"""Accès SPARQL en lecture seule : graphe RDFLib local ou serveur Apache Jena Fuseki."""
from __future__ import annotations

import base64
import json
import os
import threading
import urllib.parse
import urllib.request
from itertools import islice

from rdflib import Graph
from rdflib.plugins.sparql import prepareQuery

from .. import config

_graph: Graph | None = None
_lock = threading.Lock()


def get_graph() -> Graph:
    global _graph
    with _lock:
        if _graph is None:
            if not config.KG_FILE.exists():
                raise FileNotFoundError("Graphe de connaissances absent : lancez `build-kg`.")
            _graph = Graph().parse(config.KG_FILE, format="turtle")
        return _graph


def reset_cache() -> None:
    global _graph
    with _lock:
        _graph = None


def _check_readonly(query: str) -> str:
    """Refuse toute requête d'écriture : seules SELECT et ASK sont acceptées."""
    try:
        algebra = prepareQuery(query).algebra.name
    except Exception as e:
        raise ValueError(f"Requête SPARQL invalide ou non autorisée : {e}") from e
    if algebra not in ("SelectQuery", "AskQuery"):
        raise ValueError("Seules les requêtes SELECT et ASK sont autorisées.")
    return algebra


def run_query(query: str) -> dict:
    kind = _check_readonly(query)
    cap = config.SPARQL_MAX_ROWS
    if config.FUSEKI_URL:
        return _run_fuseki(query, cap)
    res = get_graph().query(query)
    if kind == "AskQuery":
        return {"vars": ["ask"], "rows": [[str(bool(res.askAnswer))]], "truncated": False}
    rows = [[("" if t is None else str(t)) for t in row] for row in islice(res, cap + 1)]
    return {"vars": [str(v) for v in res.vars], "rows": rows[:cap], "truncated": len(rows) > cap}


def _auth_header() -> dict:
    user, pwd = os.getenv("FUSEKI_USER", "admin"), os.getenv("FUSEKI_PASSWORD")
    if not pwd:
        return {}
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pwd}".encode()).decode()}


def _run_fuseki(query: str, cap: int) -> dict:
    req = urllib.request.Request(
        f"{config.FUSEKI_URL}/sparql", data=urllib.parse.urlencode({"query": query}).encode(),
        headers={"Accept": "application/sparql-results+json", **_auth_header()})
    with urllib.request.urlopen(req, timeout=30) as resp:   # noqa: S310 (URL de config)
        data = json.load(resp)
    if "boolean" in data:
        return {"vars": ["ask"], "rows": [[str(data["boolean"])]], "truncated": False}
    vars_ = data["head"]["vars"]
    rows = [[b.get(v, {}).get("value", "") for v in vars_] for b in data["results"]["bindings"]]
    return {"vars": vars_, "rows": rows[:cap], "truncated": len(rows) > cap}


def load_into_fuseki(path=config.KG_FILE) -> None:
    """Charge kg.ttl dans le dataset Fuseki (POST text/turtle sur /data)."""
    if not config.FUSEKI_URL:
        raise RuntimeError("FUSEKI_URL non défini.")
    with open(path, "rb") as f:
        body = f.read()
    req = urllib.request.Request(f"{config.FUSEKI_URL}/data", data=body, method="POST",
                                 headers={"Content-Type": "text/turtle", **_auth_header()})
    urllib.request.urlopen(req, timeout=300).read()   # noqa: S310
