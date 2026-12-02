"""Retouches 2D (A5) — bouton/touche « Remplacer » et libellés avec la valeur, par l'écran.

« Remplacer par la suggestion » et la touche R n'existent que s'il y a une suggestion ; les boutons
affichent la valeur (« Garder « … » », « Remplacer par « … » »). Points FABRIQUÉS.
"""
import json

import pytest

pytest.importorskip("PySide6")

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402


def _points(tmp_path, suggestion):
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({
        "version": 1, "document": "DOC", "excel": str(tmp_path / "x.xlsx"),
        "modele": "Bornier standard",
        "points": [{"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
                    "valeur": "KGCB16", "suggestion": suggestion, "colonne": "SIGNAL",
                    "page": 24, "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère",
                    "confiance": 96, "zone": None}]}, ensure_ascii=False), encoding="utf-8")
    return pj


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique(suggestion):
        p = PageRelecture()
        qtbot.addWidget(p)
        p.definir_relecture(rm.Relecture(_points(tmp_path, suggestion)))
        p.liste.setCurrentRow(0)
        p.show()
        return p
    return _fabrique


class TestRemplacer:

    def test_bouton_cache_sans_suggestion(self, page):
        p = page(None)
        assert not p.bouton_remplacer.isVisibleTo(p)

    def test_bouton_visible_avec_suggestion(self, page):
        p = page("KGBG16")
        assert p.bouton_remplacer.isVisibleTo(p)

    def test_touche_R_sans_suggestion_sans_effet(self, page):
        p = page(None)
        p.remplacer()
        assert p._relecture.point("C3")["etat"] == "a_voir"


class TestLibelles:

    def test_garder_affiche_la_valeur(self, page):
        p = page("KGBG16")
        assert "KGCB16" in p.bouton_garder.text()

    def test_remplacer_affiche_la_suggestion(self, page):
        p = page("KGBG16")
        assert "KGBG16" in p.bouton_remplacer.text()
