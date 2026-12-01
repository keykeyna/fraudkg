"""Construction du graphe de connaissances RDF (RDFLib) depuis la base de données.

Distinction importante (exigée par le sujet) :
  • base de données (SQLite)  : stockage opérationnel des avis, comptes, scores, audit ;
  • graphe de connaissances   : représentation sémantique RDF/OWL interrogeable en SPARQL ;
  • graphe de calcul (GNN)    : matrices d'adjacence + caractéristiques numériques (data/processed).
Le pont est l'identifiant : `reviews.id` ↔ IRI du KG ↔ `reviews.node_idx` (indice du nœud GNN).
"""
from __future__ import annotations

import random
from decimal import Decimal

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef

from .. import config
from ..db import Database
from ..rules import MOTIF_LABELS

YLP = Namespace(config.YLP_NS)
DATA = Namespace("http://projet6.fr/yelpchi/data/")


def iri(kind: str, ident: str) -> URIRef:
    return DATA[f"{kind}/{ident}"]


def load_ontology() -> Graph:
    g = Graph()
    g.parse(config.ONTOLOGY_DIR / "yelpchi.ttl", format="turtle")
    return g


def _select_reviews(db: Database, max_reviews: int | None, seed: int) -> list[dict]:
    rows = db.query("SELECT id, node_idx, source, reviewer_id, product_id, stars, text, label, "
                    "score, status, motifs FROM reviews")
    if not max_reviews or len(rows) <= max_reviews:
        return rows
    keep = [r for r in rows if r["source"] in ("demo", "submitted")]
    pool = [r for r in rows if r["source"] not in ("demo", "submitted")]
    pool.sort(key=lambda r: -(r["score"] or 0))
    half = max(0, (max_reviews - len(keep)) // 2)
    top, rest = pool[:half], pool[half:]
    random.Random(seed).shuffle(rest)
    return keep + top + rest[:half]


def build_data_graph(db: Database, *, max_reviews: int | None = None, seed: int = 42,
                     relation_edges_per_node: int = 0) -> Graph:
    import json
    g = Graph()
    g.bind("ylp", YLP); g.bind("data", DATA)
    reviews = _select_reviews(db, max_reviews, seed)

    for code, label in MOTIF_LABELS.items():
        m = iri("motif", code)
        g.add((m, RDF.type, YLP.Motif)); g.add((m, RDFS.label, Literal(label, lang="fr")))

    ds = db.latest_dataset()
    ds_iri = iri("dataset", str(ds["id"])) if ds else None
    if ds:
        g.add((ds_iri, RDF.type, YLP.Dataset))
        g.add((ds_iri, RDFS.label, Literal(ds["name"])))
        for k, v in (("source", ds["source_url"]), ("license", ds["license"]),
                     ("hasVersion", ds["version"])):
            if v:
                g.add((ds_iri, URIRef(f"http://purl.org/dc/terms/{k}"), Literal(v)))

    users = {r["reviewer_id"] for r in reviews if r["reviewer_id"]}
    prods = {r["product_id"] for r in reviews if r["product_id"]}
    for u in db.query("SELECT * FROM reviewers"):
        if u["id"] in users:
            s = iri("user", u["id"])
            g.add((s, RDF.type, YLP.User)); g.add((s, YLP.hasName, Literal(u["name"] or u["id"])))
            g.add((s, YLP.reviewCount, Literal(int(u["n_reviews"]))))
            if u["is_fraudster"] is not None:
                g.add((s, YLP.isFraudster, Literal(bool(u["is_fraudster"]))))
    for p in db.query("SELECT * FROM products"):
        if p["id"] in prods:
            s = iri("product", p["id"])
            g.add((s, RDF.type, YLP.Product)); g.add((s, YLP.hasName, Literal(p["name"] or p["id"])))

    for r in reviews:
        s = iri("review", r["id"])
        g.add((s, RDF.type, YLP.Review))
        if r["reviewer_id"]:
            g.add((s, YLP.writtenBy, iri("user", r["reviewer_id"])))
        if r["product_id"]:
            g.add((s, YLP.about, iri("product", r["product_id"])))
        if r["stars"] is not None:
            g.add((s, YLP.hasRating, Literal(int(r["stars"]))))
        if r["score"] is not None:
            g.add((s, YLP.fraudScore, Literal(Decimal(f"{r['score']:.4f}"), datatype=XSD.decimal)))
        if r["label"] is not None:
            g.add((s, YLP.groundTruthFraud, Literal(bool(r["label"]))))
        if r["text"]:
            g.add((s, YLP.reviewText, Literal(r["text"])))
        g.add((s, YLP.hasStatus, Literal(r["status"])))
        for m in json.loads(r["motifs"] or "[]"):
            g.add((s, YLP.hasMotif, iri("motif", m)))
        if ds_iri is not None and r["source"] in ("yelpchi", "synthetic"):
            g.add((s, YLP.fromDataset, ds_iri))

    if relation_edges_per_node > 0:
        _add_relation_edges(g, reviews, relation_edges_per_node, seed)
    return g


def _add_relation_edges(g: Graph, reviews: list[dict], k: int, seed: int) -> None:
    """Ajoute jusqu'à k voisins par nœud et par relation (échantillon des arêtes du GNN)."""
    from ..services.pipeline import load_graph
    gd = load_graph()
    by_node = {r["node_idx"]: r["id"] for r in reviews if r["node_idx"] is not None}
    prop = {"R-U-R": YLP.sameUser, "R-T-R": YLP.sameProductMonth, "R-S-R": YLP.sameProductStar}
    rng = random.Random(seed)
    for rel, adj in gd.relations.items():
        for node, rid in by_node.items():
            nb = [n for n in adj.indices[adj.indptr[node]:adj.indptr[node + 1]] if n in by_node]
            for n in rng.sample(nb, min(k, len(nb))):
                g.add((iri("review", rid), prop[rel], iri("review", by_node[int(n)])))
