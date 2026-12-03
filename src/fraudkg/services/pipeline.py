"""Ingestion : graphe → base de données ; échantillon de démonstration ; persistance du graphe."""
from __future__ import annotations

import json
from collections import Counter

import numpy as np
from scipy import sparse

from .. import config
from ..data.demo_sample import PRODUCTS, REVIEWS, USERS
from ..data.loader import (CITATION, RELATION_DESC, SOURCE_URL, GraphData, infer_entities)
from ..db import Database
from ..rules import ReviewContext, detect_motifs, score_from_motifs, status_from_score

GRAPH_NPZ = config.PROC_DIR / "graph_arrays.npz"
FEATURE_NAMES = config.PROC_DIR / "feature_names.json"


def save_graph(g: GraphData) -> None:
    np.savez_compressed(GRAPH_NPZ, features=g.features, labels=g.labels,
                        synthetic=np.array(g.synthetic))
    for r, a in g.relations.items():
        sparse.save_npz(config.PROC_DIR / f"adj_{r}.npz", a)
    FEATURE_NAMES.write_text(json.dumps(g.feature_names))


def load_graph() -> GraphData:
    if not GRAPH_NPZ.exists():
        raise FileNotFoundError("Graphe non préparé : lancez d'abord `load-data`.")
    z = np.load(GRAPH_NPZ)
    rels = {r: sparse.load_npz(config.PROC_DIR / f"adj_{r}.npz").tocsr() for r in RELATION_DESC}
    names = json.loads(FEATURE_NAMES.read_text())
    synth = bool(z["synthetic"])
    return GraphData(z["features"], z["labels"], rels, names,
                     name="YelpChi-synthetic" if synth else "YelpChi", synthetic=synth)


def ingest_graph(db: Database, g: GraphData) -> int:
    """Remplit reviewers / products / reviews à partir du graphe ; retourne l'id du dataset."""
    limits = ("Identifiants d'utilisateurs et de produits RECONSTRUITS depuis les relations "
              "(pseudonymes). Texte des avis non fourni. 32 caractéristiques anonymes. "
              "Déséquilibre de classes ≈ 14,5 % de spam. Étiquettes issues du filtre de Yelp.")
    if g.synthetic:
        limits = "JEU SYNTHÉTIQUE généré pour démonstration/tests — sans valeur scientifique."
    ds_id = db.add_dataset(
        name=g.name, version="YelpChi.mat (DGFraud)" if not g.synthetic else "synthetic-v1",
        source_url=SOURCE_URL if not g.synthetic else "fraudkg.data.synthetic",
        license="Données de recherche : vérifier les conditions d'usage ; citer " + CITATION,
        sha256=g.sha256, n_nodes=g.n_nodes, n_edges=g.n_edges, n_spam=g.n_spam,
        is_synthetic=int(g.synthetic), limits=limits)

    users, prods = infer_entities(g)
    u_cnt, p_cnt = Counter(users.tolist()), Counter(prods.tolist())
    u_spam = {u: float(g.labels[users == u].mean()) for u in u_cnt} if g.n_nodes < 200_000 else {}
    src = "synthetic" if g.synthetic else "yelpchi"

    db.executemany("INSERT OR REPLACE INTO reviewers(id,name,n_reviews,is_fraudster) VALUES (?,?,?,?)",
                   [(f"YU{u}", f"reviewer_{u}", c, int(u_spam.get(u, 0) >= 0.5)) for u, c in u_cnt.items()])
    db.executemany("INSERT OR REPLACE INTO products(id,name,category,city) VALUES (?,?,?,?)",
                   [(f"YP{p}", f"product_{p}", "Restaurant", None) for p in p_cnt])
    db.insert_reviews({
        "id": f"Y{i}", "node_idx": i, "source": src, "reviewer_id": f"YU{users[i]}",
        "product_id": f"YP{prods[i]}", "label": int(g.labels[i]), "status": "ok", "auto_status": "ok"}
        for i in range(g.n_nodes))
    db.audit("system", "ingest_graph", g.name, {"nodes": g.n_nodes, "edges": g.n_edges})
    return ds_id


def ingest_demo(db: Database) -> None:
    """Charge les 20 avis textuels de démonstration et les score avec les règles symboliques.

    Les identifiants produits sont préfixés « DP » (Demo Product) suivi du numéro (DP1..DP6)
    afin d'être reconnus par le catalogue /api/products et de recevoir automatiquement la
    photo /img/products/P{N}.jpg lors de la migration de la base. On garde aussi les avis
    et utilisateurs sous ce même préfixe pour rester cohérent.
    """
    # Les identifiants dans PRODUCTS sont déjà « P1 »..« P6 » : on remplace le P par DP.
    db.executemany("INSERT OR REPLACE INTO products(id,name,category,city,photo) VALUES (?,?,?,?,?)",
                   [(pid.replace("P", "DP", 1), n, c, v, f"/img/products/{pid}.jpg")
                    for pid, n, c, v in PRODUCTS])
    n_user = Counter(r[2] for r in REVIEWS)
    n_prod = Counter(r[3] for r in REVIEWS)
    db.executemany("INSERT OR REPLACE INTO reviewers(id,name,n_reviews,is_fraudster) VALUES (?,?,?,?)",
                   [(f"D{u}", name, n_user[u], fr) for u, name, fr in USERS])
    rows = []
    for rid, text, u, p, stars, label in REVIEWS:
        ctx = ReviewContext(user_prev=n_user[u] - 1, product_prev=n_prod[p] - 1)
        motifs = detect_motifs(text, stars, ctx)
        score = score_from_motifs(motifs)
        st = status_from_score(score, len(motifs))
        rows.append({"id": f"D{rid}", "source": "demo", "reviewer_id": f"D{u}",
                     "product_id": p.replace("P", "DP", 1),
                     "stars": stars, "text": text, "label": label, "rules_score": score,
                     "score": score, "auto_status": st, "status": st, "motifs": motifs})
    db.insert_reviews(rows)
    db.execute("UPDATE reviews SET created_at = '2026-01-01 00:00:00' WHERE source = 'demo'")
