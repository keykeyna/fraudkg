"""Chargement de YelpChi (fichier .mat du dépôt DGFraud / CARE-GNN) en `GraphData`.

Clés attendues dans le .mat : `features` (N×32), `label` (N), `net_rur`, `net_rtr`,
`net_rsr` (matrices d'adjacence creuses N×N). Voir docs/DATASET_CARD.md.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.csgraph import connected_components

RELATIONS = {"R-U-R": "net_rur", "R-T-R": "net_rtr", "R-S-R": "net_rsr"}
RELATION_DESC = {
    "R-U-R": "avis du même utilisateur",
    "R-T-R": "même produit, même mois",
    "R-S-R": "même produit, même note (étoiles)",
}
SOURCE_URL = "https://github.com/safe-graph/DGFraud (dataset/YelpChi.zip) ; DGL : dgl.data.FraudYelpDataset"
CITATION = ("Rayana & Akoglu, KDD 2015 (collecte YelpChi) ; "
            "Dou et al., CIKM 2020, arXiv:2008.08692 (graphe multi-relations)")


@dataclass
class GraphData:
    features: np.ndarray                 # (N, F) float32
    labels: np.ndarray                   # (N,) int64 — 1 = spam
    relations: dict[str, sparse.csr_matrix]
    feature_names: list[str] = field(default_factory=list)
    name: str = "YelpChi"
    synthetic: bool = False
    sha256: str | None = None
    source_path: str | None = None

    @property
    def n_nodes(self) -> int:
        return int(self.features.shape[0])

    @property
    def n_edges(self) -> int:
        return int(sum(a.nnz for a in self.relations.values()))

    @property
    def n_spam(self) -> int:
        return int(self.labels.sum())


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


def _clean_adj(a, n: int) -> sparse.csr_matrix:
    a = sparse.csr_matrix(a, dtype=np.float32)
    if a.shape != (n, n):
        raise ValueError(f"matrice d'adjacence de forme {a.shape}, attendu {(n, n)}")
    a.setdiag(0)
    a.eliminate_zeros()
    a.data[:] = 1.0
    return a


def load_yelpchi_mat(path: str | Path) -> GraphData:
    from scipy.io import loadmat

    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(
            f"{path} introuvable. Téléchargez YelpChi.zip (voir docs/DATASET_CARD.md), "
            "extrayez YelpChi.mat dans data/raw/, ou lancez avec --synthetic.")
    m = loadmat(path)
    missing = [k for k in ("features", "label", *RELATIONS.values()) if k not in m]
    if missing:
        raise KeyError(f"clés absentes du .mat : {missing}")
    feats = m["features"]
    feats = feats.toarray() if sparse.issparse(feats) else np.asarray(feats)
    feats = feats.astype(np.float32)
    labels = np.asarray(m["label"]).ravel().astype(np.int64)
    n = feats.shape[0]
    if labels.shape[0] != n:
        raise ValueError("nombre de labels ≠ nombre de nœuds")
    rels = {name: _clean_adj(m[key], n) for name, key in RELATIONS.items()}
    return GraphData(feats, labels, rels, [f"f{i:02d}" for i in range(feats.shape[1])],
                     name="YelpChi", synthetic=False, sha256=sha256_file(path),
                     source_path=str(path))


def infer_entities(g: GraphData) -> tuple[np.ndarray, np.ndarray]:
    """Reconstruit des identifiants d'utilisateurs et de produits à partir des relations.

    YelpChi.mat ne fournit pas les identifiants : R-U-R relie les avis d'un même utilisateur
    (composantes connexes = utilisateurs) ; R-T-R ∪ R-S-R relient des avis d'un même produit
    (composantes connexes = produits). Reconstruction fidèle à la définition des relations,
    mais à considérer comme APPROXIMATIVE (identifiants pseudonymes).
    """
    _, users = connected_components(g.relations["R-U-R"], directed=False)
    _, prods = connected_components(g.relations["R-T-R"] + g.relations["R-S-R"], directed=False)
    return users.astype(np.int64), prods.astype(np.int64)
