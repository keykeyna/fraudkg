"""Interface en ligne de commande : python -m fraudkg <commande>."""
from __future__ import annotations

import argparse
import sys

from . import config
from .db import Database


def _init_db(db: Database) -> None:
    db.init()
    pwd = db.bootstrap_admin()
    print(f"Base initialisée : {db.path}")
    if pwd:
        print(f"Compte admin créé : {config.ADMIN_USER} / {pwd}   (notez-le, il ne sera plus affiché)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="fraudkg", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="crée la base et le compte administrateur")
    p = sub.add_parser("load-data", help="charge YelpChi.mat (ou un jeu synthétique) en base")
    p.add_argument("--mat", default=str(config.YELPCHI_MAT))
    p.add_argument("--synthetic", type=int, metavar="N", help="graphe synthétique de N avis (démo)")
    p.add_argument("--no-demo", action="store_true", help="ne pas charger les 20 avis textuels de démo")
    p = sub.add_parser("train", help="baselines + GNN, scores, explications")
    p.add_argument("--epochs", type=int, default=200)
    p.add_argument("--hidden", type=int, default=64)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--no-gnn", action="store_true", help="baselines uniquement (sans PyTorch)")
    p.add_argument("--explain", type=int, default=300, help="nombre d'alertes expliquées")
    p = sub.add_parser("evaluate", help="évaluation multi-graines (moyenne ± écart-type) + rapport")
    p.add_argument("--seeds", type=int, default=5, help="nombre de graines (42, 43, …)")
    p.add_argument("--epochs", type=int, default=200)
    p.add_argument("--hidden", type=int, default=64)
    p.add_argument("--no-gnn", action="store_true", help="modèles de référence uniquement")
    sub.add_parser("doctor", help="diagnostic de l'installation (dépendances, base, données, secrets)")
    p = sub.add_parser("build-kg", help="RDF + SHACL + inférence + export Turtle")
    p.add_argument("--max-reviews", type=int, default=None)
    p.add_argument("--relation-edges", type=int, default=0)
    p.add_argument("--owl-rl", action="store_true")
    sub.add_parser("load-fuseki", help="charge kg.ttl dans Apache Jena Fuseki (FUSEKI_URL)")
    p = sub.add_parser("serve", help="lance l'API et l'interface web")
    p.add_argument("--host", default="127.0.0.1"); p.add_argument("--port", type=int, default=8000)
    p = sub.add_parser("demo", help="enchaîne : init-db, données synthétiques, train, build-kg")
    p.add_argument("--n", type=int, default=4000)
    p.add_argument("--no-gnn", action="store_true")
    a = ap.parse_args(argv)
    db = Database()

    if a.cmd == "init-db":
        _init_db(db)
    elif a.cmd in ("load-data", "demo"):
        from .data import load_yelpchi_mat, make_synthetic_graph
        from .services.pipeline import ingest_demo, ingest_graph, save_graph
        _init_db(db)
        n = getattr(a, "n", None) or getattr(a, "synthetic", None)
        g = make_synthetic_graph(n) if n else load_yelpchi_mat(a.mat)
        save_graph(g); ingest_graph(db, g)
        if not getattr(a, "no_demo", False):
            ingest_demo(db)
        print(f"{g.name} : {g.n_nodes} avis, {g.n_edges} arêtes, {g.n_spam} spam chargés.")
        if a.cmd == "demo":
            from .ml.train import run_training
            run_training(db, use_gnn=not a.no_gnn, epochs=100)
            from .kg.build import build_kg
            build_kg(db, max_reviews=5000)
    elif a.cmd == "train":
        from .ml.train import run_training
        run_training(db, seed=a.seed, epochs=a.epochs, hidden=a.hidden, use_gnn=not a.no_gnn,
                     n_explain=a.explain)
    elif a.cmd == "evaluate":
        from .ml.evaluate import evaluate_models, save_report
        from .services.pipeline import load_graph
        res = evaluate_models(load_graph(), [42 + i for i in range(a.seeds)], use_gnn=not a.no_gnn,
                              epochs=a.epochs, hidden=a.hidden)
        js, md = save_report(res)
        print(f"Rapport : {md}\nDonnées brutes : {js}")
    elif a.cmd == "doctor":
        from .doctor import run_doctor
        return run_doctor(db)
    elif a.cmd == "build-kg":
        from .kg.build import build_kg
        build_kg(db, max_reviews=a.max_reviews, relation_edges=a.relation_edges, owl_rl=a.owl_rl)
    elif a.cmd == "load-fuseki":
        from .kg.endpoint import load_into_fuseki
        load_into_fuseki(); print("kg.ttl chargé dans Fuseki.")
    elif a.cmd == "serve":
        import uvicorn
        uvicorn.run("fraudkg.api.main:app", host=a.host, port=a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
