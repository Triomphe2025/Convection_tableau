"""Préambule 2E (b) — largeur de l'écran Relecture : l'ouvrir ne force plus une fenêtre large.

Avec un nom de document de 60 caractères et des valeurs de 40, le minimum de la page tient sous
1280 px (titre élidé + nom complet en infobulle, ligne d'aide des raccourcis qui passe à la ligne,
champs qui peuvent rétrécir) et la fenêtre garde 1360 x 880 à l'ouverture. Point FABRIQUÉ.
"""
import json

import pytest

pytest.importorskip("PySide6")

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402


def _relecture(tmp_path, document, valeur):
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({
        "version": 1, "document": document, "excel": str(tmp_path / "x.xlsx"),
        "modele": "Bornier standard",
        "points": [{"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
                    "valeur": valeur, "suggestion": "B" * 40, "colonne": "SIGNAL", "page": 24,
                    "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère",
                    "confiance": 96, "zone": None}]}, ensure_ascii=False), encoding="utf-8")
    return rm.Relecture(pj)


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique():
        p = PageRelecture()
        qtbot.addWidget(p)
        p.definir_relecture(_relecture(tmp_path, "D" * 60, "A" * 40))
        p.liste.setCurrentRow(0)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        return p
    return _fabrique


class TestLargeur:

    def test_minimum_sous_1280(self, page):
        # Nom de 60 car. + valeurs de 40 : le minimum de la page ne dépasse plus 1280 px.
        assert page().minimumSizeHint().width() <= 1280

    def test_1360x880_est_au_dessus_du_minimum(self, page):
        # « La fenêtre garde 1360 x 880 » = 1360 x 880 est au-dessus du plancher de la page,
        # donc rien ne la force à grossir. (Le plateau offscreen des tests n'a pas de
        # gestionnaire de fenêtres : il ignore resize() et affiche au sizeHint ; on vérifie
        # donc le minimum, qui est ce qui forçait l'élargissement — 1420 px avant le correctif.)
        mn = page().minimumSizeHint()
        assert mn.width() <= 1360 and mn.height() <= 880

    def test_titre_abrege_nom_complet_en_infobulle(self, page):
        p = page()
        assert "D" * 60 not in p.titre.text()     # titre élidé
        assert "…" in p.titre.text()
        assert "D" * 60 in p.titre.toolTip()        # nom complet en infobulle
