"""Raisonnement : règles SPARQL CONSTRUCT (+ fermeture RDFS/OWL-RL optionnelle) et vérification.

Connaissances DÉDUITES (absentes des données brutes) :
  R1  ylp:FlaggedReview      : avis dont le statut est « confirmed » ou « suspect »
  R2  ylp:SuspiciousUser     : auteur d'au moins 2 avis signalés
  R3  ylp:TargetedProduct    : produit visé par ≥ 3 avis signalés écrits par ≥ 2 auteurs distincts
  R4  ylp:suspectedBecause   : avis signalé d'un auteur suspect (ylp:RepeatOffender)
  R5  ylp:suspectedBecause   : avis signalé sur un produit ciblé (ylp:ProductTargeting)
Chaque règle est vérifiable : `verify_inference` recalcule les mêmes ensembles en SQL.
"""
from __future__ import annotations

from rdflib import RDF, Graph

from ..db import Database
from .builder import YLP

PREFIX = f"PREFIX ylp: <{YLP}>\n"

RULES: list[tuple[str, str]] = [
    ("R1_FlaggedReview", PREFIX + """
CONSTRUCT { ?r a ylp:FlaggedReview }
WHERE { ?r a ylp:Review ; ylp:hasStatus ?s . FILTER(?s IN ("confirmed","suspect")) }"""),
    ("R2_SuspiciousUser", PREFIX + """
CONSTRUCT { ?u a ylp:SuspiciousUser }
WHERE { { SELECT ?u (COUNT(?r) AS ?n) WHERE { ?r a ylp:FlaggedReview ; ylp:writtenBy ?u }
          GROUP BY ?u HAVING (COUNT(?r) >= 2) } }"""),
    ("R3_TargetedProduct", PREFIX + """
CONSTRUCT { ?p a ylp:TargetedProduct }
WHERE { { SELECT ?p (COUNT(?r) AS ?n) (COUNT(DISTINCT ?u) AS ?nu) WHERE {
            ?r a ylp:FlaggedReview ; ylp:about ?p ; ylp:writtenBy ?u }
          GROUP BY ?p HAVING (COUNT(?r) >= 3 && COUNT(DISTINCT ?u) >= 2) } }"""),
    ("R4_RepeatOffender", PREFIX + """
CONSTRUCT { ?r ylp:suspectedBecause ylp:RepeatOffender }
WHERE { ?r a ylp:FlaggedReview ; ylp:writtenBy ?u . ?u a ylp:SuspiciousUser }"""),
    ("R5_ProductTargeting", PREFIX + """
CONSTRUCT { ?r ylp:suspectedBecause ylp:ProductTargeting }
WHERE { ?r a ylp:FlaggedReview ; ylp:about ?p . ?p a ylp:TargetedProduct }"""),
]


def apply_rules(g: Graph) -> dict[str, int]:
    """Applique R1→R5 dans l'ordre (chaque règle dépend des précédentes). Retourne les ajouts."""
    added = {}
    for name, q in RULES:
        before = len(g)
        for triple in g.query(q):
            g.add(triple)
        added[name] = len(g) - before
    return added


def owl_rl_closure(g: Graph) -> int:
    """Fermeture OWL-RL (inverses, symétrie, sous-classes). Optionnel : coûteux sur gros graphes."""
    import owlrl
    before = len(g)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics).expand(g)
    return len(g) - before


def verify_inference(db: Database, g: Graph) -> dict:
    """Recalcule en SQL les ensembles déduits et les compare à ceux du graphe RDF."""
    sql_users = {r["reviewer_id"] for r in db.query(
        "SELECT reviewer_id FROM reviews WHERE status IN ('confirmed','suspect') "
        "AND reviewer_id IS NOT NULL GROUP BY reviewer_id HAVING COUNT(*) >= 2")}
    sql_prods = {r["product_id"] for r in db.query(
        "SELECT product_id FROM reviews WHERE status IN ('confirmed','suspect') "
        "AND product_id IS NOT NULL GROUP BY product_id "
        "HAVING COUNT(*) >= 3 AND COUNT(DISTINCT reviewer_id) >= 2")}
    kg_users = {str(s).rsplit("/user/", 1)[1] for s in g.subjects(RDF.type, YLP.SuspiciousUser)}
    kg_prods = {str(s).rsplit("/product/", 1)[1] for s in g.subjects(RDF.type, YLP.TargetedProduct)}
    present_u = {str(s) for s in g.subjects(RDF.type, YLP.User)}
    full = len(present_u) == db.one("SELECT COUNT(DISTINCT reviewer_id) n FROM reviews")["n"]
    if full:   # KG complet : égalité exacte des ensembles
        return {"scope": "complet",
                "SuspiciousUser": {"sql": len(sql_users), "kg": len(kg_users), "ok": sql_users == kg_users},
                "TargetedProduct": {"sql": len(sql_prods), "kg": len(kg_prods), "ok": sql_prods == kg_prods}}
    # KG sous-échantillonné : on vérifie la CORRECTION (tout ce qui est déduit est vrai en SQL)
    return {"scope": "sous-échantillon (vérification de correction : KG ⊆ SQL)",
            "SuspiciousUser": {"kg": len(kg_users), "ok": kg_users <= sql_users},
            "TargetedProduct": {"kg": len(kg_prods), "ok": kg_prods <= sql_prods}}
