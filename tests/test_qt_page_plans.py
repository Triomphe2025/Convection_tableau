"""Phase 2F F3b — écran Plans → DXF (accueil) : finesse, Mode expert, lancement.

La finesse donne les paramètres internes ; en Mode expert, « nombre de points » et « seuil texte »
priment ; « Lancer » émet (travaux, params). QSettings isolés, données fabriquées.
"""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from trios_qt import plans, reglages  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_plans import PagePlans  # noqa: E402


@pytest.fixture
def page(qtbot, tmp_path, monkeypatch):
    reglages.configurer_pour_tests(tmp_path)
    creer_application([])

    def _fabrique():
        p = PagePlans()
        qtbot.addWidget(p)
        return p
    return _fabrique


class TestFinesse:

    def test_defaut_standard(self, page):
        assert page().params_courants() == plans.finesse_params("standard")

    def test_choisir_precis(self, page):
        p = page()
        p._choisir("precis")
        assert p.params_courants() == plans.finesse_params("precis")


class TestExpert:

    def test_cache_hors_mode_expert_params_de_finesse(self, page):
        reglages.ecrire_mode_expert(False)
        p = page()
        assert p.bloc_expert.isHidden() is True
        assert p.params_courants() == plans.finesse_params("standard")

    def test_mode_expert_les_champs_priment(self, page):
        reglages.ecrire_mode_expert(True)
        p = page()
        assert p.bloc_expert.isHidden() is False
        p.champ_points.setText("250")
        assert p.params_courants()["max_samples"] == 250     # prime sur le niveau

    def test_case_moteur_classique(self, page):
        reglages.ecrire_mode_expert(True)
        p = page()
        assert "moteur" not in p.params_courants()           # décochée : moteur avancé par défaut
        p.case_classique.setChecked(True)
        assert p.params_courants()["moteur"] == "classique"  # cochée : ancien moteur


class TestLancer:

    def test_lance_avec_travaux_et_params(self, page, tmp_path):
        p = page()
        plan = tmp_path / "P1.pdf"
        plan.write_bytes(b"%PDF-1.4\n")
        p.liste.addItem(str(plan))
        recus = []
        p.lancer_demande.connect(lambda t, params: recus.append((t, params)))
        p.bouton_lancer.click()
        assert recus
        travaux, params = recus[0]
        assert travaux == [(plan, plan.parent)]
        assert params == plans.finesse_params("standard")

    def test_sans_plan_ne_lance_pas(self, page):
        p = page()
        recus = []
        p.lancer_demande.connect(lambda *a: recus.append(a))
        p.bouton_lancer.click()
        assert recus == []


class TestHauteurListePure:
    """Finition 2c-bis : la liste prend la hauteur de son contenu (bornée, pas de grand vide)."""

    def test_hauteur_suit_le_nombre(self):
        # cadre (6) + nb lignes × hauteur de ligne ; au moins une ligne
        assert plans.hauteur_liste(3, 20) == 6 + 3 * 20
        assert plans.hauteur_liste(0, 20) == 6 + 1 * 20

    def test_hauteur_plafonnee(self):
        # au-delà de max_visible, on ne grandit plus (la liste défile)
        assert plans.hauteur_liste(50, 20, max_visible=8) == 6 + 8 * 20
        assert plans.hauteur_liste(2, 20) < plans.hauteur_liste(6, 20)


class TestEtiquetteCalques:
    """Retouche : le compte d'entités est celui du plan affiché (« Plan 002 · N entités »)."""

    def test_numero_de_plan_depuis_le_nom(self):
        assert plans.etiquette_calques("P1B-C-204-037-002.tif", 933) == "Plan 002 · 933 entités"

    def test_sans_numero_garde_le_nom(self):
        assert plans.etiquette_calques("croquis.tif", 5) == "croquis · 5 entités"

    def test_sans_plan(self):
        assert plans.etiquette_calques("", 0) == "0 entités"


class TestHauteurListeFenetre:
    """La liste ne s'étire plus (plus de grand vide avant « Ajouter des plans… »)."""

    def test_liste_ne_s_etire_pas(self, page):
        from PySide6.QtWidgets import QSizePolicy
        p = page()
        p.ajouter_fichiers([Path("a.tif")])
        assert p.liste.sizePolicy().verticalPolicy() != QSizePolicy.Policy.Expanding

    def test_hauteur_suit_le_contenu_et_bornee(self, page):
        p = page()
        p.ajouter_fichiers([Path(f"p{i}.tif") for i in range(2)])
        h2 = p.liste.maximumHeight()
        p.ajouter_fichiers([Path(f"q{i}.tif") for i in range(10)])    # total 12 > max_visible
        h12 = p.liste.maximumHeight()
        assert 0 < h2 < h12                   # grandit avec le contenu…
        assert h12 < 16777215                 # …mais plus la hauteur immense par défaut (vide)
