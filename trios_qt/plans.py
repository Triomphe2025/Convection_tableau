"""Aides pures de l'écran Plans → DXF (phase 2F), hors Qt.

Niveaux de finesse (Rapide / Standard / Précis) → paramètres internes du pipeline (mêmes valeurs
que les réglages manuels ; « standard » = les défauts de Config), et regroupement des 7 étapes du
vectoriseur en 5 étapes affichées (comme docs/maquettes/08_traitement_plan).
"""
import re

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


def texte_fin_dossier(dxf_nom, nb_folios) -> str:
    """Résumé de l'écran de fin : « Dossier écrit : <nom> · N folios » (sans compte si None)."""
    if nb_folios is None:
        return f"Dossier écrit : {dxf_nom}"
    mot = "folio" if nb_folios == 1 else "folios"
    return f"Dossier écrit : {dxf_nom} · {nb_folios} {mot}"


def etiquette_calques(plan_nom, n) -> str:
    """Compte d'entités du plan AFFICHÉ (pas de la série) : « Plan 002 · N entités » (numéro tiré
    du nom du plan), « <nom> · N entités » sans numéro, « N entités » sans plan."""
    if not plan_nom:
        return f"{n} entités"
    import pathlib
    stem = pathlib.Path(plan_nom).stem
    m = re.search(r"(\d+)$", stem)
    tete = f"Plan {m.group(1)}" if m else stem
    return f"{tete} · {n} entités"


def hauteur_liste(nb, hauteur_ligne, cadre=6, min_visible=1, max_visible=8) -> int:
    """Hauteur pour afficher la file de plans à la taille de son contenu (bornée à max_visible
    lignes, au moins min_visible) : plus de grand vide avant « Ajouter… »."""
    lignes = max(min_visible, min(int(nb), max_visible))
    return int(cadre + lignes * hauteur_ligne)
