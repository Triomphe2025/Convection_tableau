"""Retouches 2F R1 — garde-fou permanent de navigation par la fenêtre principale.

Pour chaque entrée de la barre latérale, on clique comme un utilisateur et on vérifie que l'écran
affiché est le bon (par sa classe) et qu'il porte ses éléments principaux — pas seulement un
titre. Ce test protège les phases suivantes : si un écran redevient une page vide (câblage perdu),
il casse. Conforme à la règle « les captures et tests d'écran passent par la fenêtre principale ».
"""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QLineEdit, QPushButton  # noqa: E402

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import NAV_BAS, NAV_PRINCIPALE, FenetrePrincipale  # noqa: E402
from trios_qt.page_convertir import PageConvertir  # noqa: E402
from trios_qt.page_mise_en_forme import PageMiseEnForme  # noqa: E402
from trios_qt.page_plans import PagePlans  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402
from trios_qt.page_reglages import PageReglages  # noqa: E402


# Écrans réels montés derrière une entrée de la barre latérale (classe attendue).
ECRANS_REELS = {
    "convertir": PageConvertir,
    "relecture": PageRelecture,
    "mise_en_forme": PageMiseEnForme,
    "plans": PagePlans,
    "reglages": PageReglages,
}
TOUTES_CLES = [cle for cle, _, _ in (*NAV_PRINCIPALE, *NAV_BAS)]


@pytest.fixture
def fenetre(qtbot):
    creer_application([])
    f = FenetrePrincipale()
    qtbot.addWidget(f)
    return f


class TestNavigationBarreLaterale:

    def test_chaque_entree_navigue(self, fenetre):
        # Toute entrée de la barre latérale change d'écran au clic (Aide comprise, squelette).
        for cle in TOUTES_CLES:
            fenetre.boutons[cle].click()
            assert fenetre.ecran_courant() == cle, f"clic {cle} n'affiche pas l'écran {cle}"

    def test_ecran_reel_par_classe(self, fenetre):
        # L'écran affiché porte une instance de la bonne classe (pas la page générique à titre).
        for cle, classe in ECRANS_REELS.items():
            fenetre.boutons[cle].click()
            page = fenetre.pages[cle]
            assert page.findChild(classe) is not None, f"{cle} ne contient pas {classe.__name__}"

    def test_ecran_reel_a_ses_elements(self, fenetre):
        # Chaque écran réel porte plusieurs widgets interactifs — pas seulement un titre.
        for cle in ECRANS_REELS:
            fenetre.boutons[cle].click()
            page = fenetre.pages[cle]
            interactifs = page.findChildren(QPushButton) + page.findChildren(QLineEdit)
            assert len(interactifs) >= 2, f"{cle} n'a que {len(interactifs)} interactif(s)"


class TestElementsPrincipaux:
    """Les écrans précisément signalés (Mise en forme, Plans) portent leurs éléments clés."""

    def test_mise_en_forme_a_ses_deux_cartes(self, fenetre):
        fenetre.boutons["mise_en_forme"].click()
        ecran = fenetre.pages["mise_en_forme"].findChild(PageMiseEnForme)
        assert ecran.bouton_formater is not None    # carte « Mettre en forme un Excel »
        assert ecran.bouton_espacer is not None      # carte « Reprendre les espacements du PDF »

    def test_plans_a_sa_finesse_et_son_bouton(self, fenetre):
        fenetre.boutons["plans"].click()
        ecran = fenetre.pages["plans"].findChild(PagePlans)
        assert len(ecran.boutons_finesse) == 3       # Rapide / Standard / Précis
        assert ecran.bouton_lancer is not None        # « Lancer la vectorisation »
