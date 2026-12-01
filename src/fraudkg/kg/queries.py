"""Requêtes SPARQL d'exemple (affichées dans l'interface)."""
PREFIX = "PREFIX ylp: <http://projet6.fr/yelpchi#>\nPREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"

SAMPLE_QUERIES = [
    {"name": "Top 10 avis les plus suspects", "q": PREFIX + """SELECT ?review ?user ?produit ?score WHERE {
  ?review a ylp:Review ; ylp:writtenBy ?user ; ylp:about ?produit ; ylp:fraudScore ?score .
} ORDER BY DESC(?score) LIMIT 10"""},
    {"name": "Utilisateurs suspects (inférence R2)", "q": PREFIX + """SELECT ?user (COUNT(?r) AS ?nbAlertes) WHERE {
  ?user a ylp:SuspiciousUser . ?r ylp:writtenBy ?user ; a ylp:FlaggedReview .
} GROUP BY ?user ORDER BY DESC(?nbAlertes) LIMIT 20"""},
    {"name": "Produits ciblés (inférence R3)", "q": PREFIX + """SELECT ?produit (COUNT(?r) AS ?nbAlertes) WHERE {
  ?produit a ylp:TargetedProduct . ?r ylp:about ?produit ; a ylp:FlaggedReview .
} GROUP BY ?produit ORDER BY DESC(?nbAlertes) LIMIT 20"""},
    {"name": "Motifs les plus fréquents", "q": PREFIX + """SELECT ?motif (COUNT(?r) AS ?n) WHERE {
  ?r ylp:hasMotif ?m . ?m rdfs:label ?motif .
} GROUP BY ?motif ORDER BY DESC(?n)"""},
    {"name": "Pourquoi cet avis est-il suspect ? (raisons déduites)", "q": PREFIX + """SELECT ?review ?raison WHERE {
  ?review ylp:suspectedBecause ?r . ?r rdfs:label ?raison .
} LIMIT 20"""},
    {"name": "Fraudeurs connus ayant des avis non signalés (faux négatifs)", "q": PREFIX + """SELECT ?review ?score WHERE {
  ?review ylp:groundTruthFraud true ; ylp:hasStatus "ok" ; ylp:fraudScore ?score .
} ORDER BY DESC(?score) LIMIT 20"""},
    {"name": "Nombre d'avis par statut", "q": PREFIX + """SELECT ?statut (COUNT(?r) AS ?n) WHERE {
  ?r a ylp:Review ; ylp:hasStatus ?statut .
} GROUP BY ?statut"""},
]
