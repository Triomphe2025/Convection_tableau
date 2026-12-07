"""Aides pures de l'écran Plans → DXF (phase 2F), hors Qt.

Niveaux de finesse (Rapide / Standard / Précis) → paramètres internes du pipeline (mêmes valeurs
que les réglages manuels ; « standard » = les défauts de Config), et regroupement des 7 étapes du
vectoriseur en 5 étapes affichées (comme docs/maquettes/08_traitement_plan).
"""
from config import Config

NIVEAUX = ("rapide", "standard", "precis")
_LIBELLE_NIVEAU = {"rapide": "Rapide", "standard": "Standard", "precis": "Précis"}

# Étapes internes du vectoriseur → étape affichée (maquette). Plusieurs internes → une affichée.
_ETAPE_AFFICHEE = {
    "chargement": "Nettoyage",
    "pretraitement": "Nettoyage",
    "separation": "Textes et traits",
    "squelettisation": "Squelette",
    "graphe": "Vecteurs",
    "vectorisation": "Vecteurs",
    "export": "Export DXF",
}
ETAPES_AFFICHEES = ("Nettoyage", "Textes et traits", "Squelette", "Vecteurs", "Export DXF")


def finesse_params(niveau) -> dict:
    """Paramètres internes d'un niveau de finesse (max_samples, text_thresh_px)."""
    table = Config.CAD_FINESSE
    return dict(table.get(niveau, table["standard"]))


def libelle_niveau(niveau) -> str:
    return _LIBELLE_NIVEAU.get(niveau, niveau)


def etape_affichee(nom_interne) -> str:
    """Étape affichée pour une étape interne du vectoriseur (ou le nom tel quel si inconnu)."""
    return _ETAPE_AFFICHEE.get(nom_interne, nom_interne)
