"""Validation SHACL (pySHACL) du graphe de données contre ontology/shapes.ttl."""
from __future__ import annotations

from rdflib import RDF, Graph, Namespace

from .. import config
from .builder import load_ontology

SH = Namespace("http://www.w3.org/ns/shacl#")


def validate_shacl(data: Graph) -> dict:
    from pyshacl import validate
    shapes = Graph().parse(config.ONTOLOGY_DIR / "shapes.ttl", format="turtle")
    conforms, _report_graph, report_text = validate(
        data, shacl_graph=shapes, ont_graph=load_ontology(), inference="rdfs",
        abort_on_first=False, meta_shacl=False, advanced=False)
    n_viol = report_text.count("Constraint Violation")
    return {"conforms": bool(conforms), "n_violations": n_viol,
            "n_shapes": len(list(shapes.subjects(RDF.type, SH.NodeShape))),
            "report": report_text[:4000]}
