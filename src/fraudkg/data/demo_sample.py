"""Échantillon pédagogique de 20 avis (repris de la maquette HTML).

Données FICTIVES, avec texte, utilisées pour la démonstration des règles symboliques
et de l'interface. YelpChi.mat ne contient pas le texte des avis.
"""
PRODUCTS = [
    ("P1", "Trattoria Bella", "Italien", "Bujumbura"), ("P2", "Le Petit Marché", "Français", "Gitega"),
    ("P3", "Sakura Sushi House", "Japonais", "Bujumbura"), ("P4", "Café du Lac", "Café", "Ngozi"),
    ("P5", "Spice Garden", "Indien", "Bujumbura"), ("P6", "Pizzeria Roma", "Italien", "Bujumbura"),
]
# (id, nom, est_fraudeur)
USERS = [("U1", "alice_m", 0), ("U2", "bob_k", 0), ("U3", "carol_d", 0), ("U4", "review_bro", 1),
         ("U5", "foodie99", 0), ("U6", "mike_r", 1), ("U7", "nina_p", 0), ("U8", "promo_agent", 1),
         ("U9", "sam_b", 0), ("U10", "grace_l", 0)]
# (id, texte, user, produit, étoiles, label)
REVIEWS = [
    ("R1", "Service impeccable, plats savoureux. Je recommande vivement !", "U1", "P1", 5, 0),
    ("R2", "Cadre agréable mais service un peu lent ce soir-là.", "U1", "P3", 3, 0),
    ("R3", "Incroyable !!! Le meilleur restaurant de la ville !!!!! 🌟🌟🌟", "U4", "P1", 5, 1),
    ("R4", "Très bon rapport qualité-prix, à refaire.", "U2", "P2", 4, 0),
    ("R5", "Parfait parfait parfait, tout est parfait ici !!!", "U4", "P6", 5, 1),
    ("R6", "Sushi frais, présentation soignée. Prix un peu élevé.", "U3", "P3", 4, 0),
    ("R7", "Pizza délicieuse, pâte fine comme j'aime.", "U5", "P6", 5, 0),
    ("R8", "ÉVITEZ cet endroit !!! Horrible, à fuir !!!!!!", "U6", "P2", 1, 1),
    ("R9", "Cadre chaleureux, patron sympa. Bonne adresse.", "U3", "P4", 4, 0),
    ("R10", "MEILLEUR restaurant jamais vu !! Tout est parfait !!!", "U8", "P5", 5, 1),
    ("R11", "Curry savoureux, portions généreuses.", "U5", "P5", 4, 0),
    ("R12", "Service rapide, café correct.", "U7", "P4", 3, 0),
    ("R13", "Fuyez fuyez fuyez !!! Le pire du monde !!!!!!", "U8", "P3", 1, 1),
    ("R14", "Belle terrasse, desserts maison délicieux.", "U3", "P1", 5, 0),
    ("R15", "Endroit magnifique et personnel adorable.", "U10", "P6", 5, 0),
    ("R16", "OMG le meilleur de ma vie !!! Vous DEVEZ y aller !!!", "U6", "P1", 5, 1),
    ("R17", "Repas correct sans plus.", "U9", "P2", 3, 0),
    ("R18", "Pâte trop cuite mais garniture bonne.", "U10", "P6", 3, 0),
    ("R19", "EXTRAORDINAIRE !!! Tout est sublime !!! Vous allez adorer !!!", "U8", "P1", 5, 1),
    ("R20", "Sushi de bonne qualité, ambiance zen.", "U5", "P3", 4, 0),
]
