"""Pipeline complet du graphe de connaissances : construire → valider (SHACL) → inférer → exporter."""
from __future__ import annotations

import json

from .. import config
from ..db import Database
from .builder import build_data_graph, load_ontology
from .endpoint import reset_cache
from .inference import apply_rules, owl_rl_closure, verify_inference
from .validate import validate_shacl


def build_kg(db: Database, *, max_reviews: int | None = None, relation_edges: int = 0,
             owl_rl: bool = False, log=print) -> dict:
    data = build_data_graph(db, max_reviews=max_reviews, relation_edges_per_node=relation_edges)
    log(f"Données RDF : {len(data)} triplets")

    report = validate_shacl(data)
    log(f"SHACL : conforme={report['conforms']} ({report['n_violations']} violation(s))")

    full = load_ontology() + data
    added = apply_rules(full)
    log(f"Inférence SPARQL : {added}")
    if owl_rl:
        log(f"OWL-RL : +{owl_rl_closure(full)} triplets")
    check = verify_inference(db, full)
    log(f"Vérification inférence : {check}")

    full.serialize(config.KG_FILE, format="turtle")
    reset_cache()
    summary = {"triples_data": len(data), "triples_total": len(full), "shacl": report,
               "inference_added": added, "inference_check": check}
    (config.KG_DIR / "kg_report.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary
