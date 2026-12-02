"""Retouches 2D (B) — structure visuelle de l'écran Relecture (le rendu fin est vérifié par
capture côte à côte). Points FABRIQUÉS.
"""
import json

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QGraphicsRectItem  # noqa: E402

import fitz  # noqa: E402

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402


def _page_png(tmp_path):
    pdf = tmp_path / "p.pdf"
    d = fitz.open()
    d.new_page(width=300, height=400).insert_text((30, 60), "BORNE SIGNAL KGCB16")
    d.save(pdf)
    d.close()
    png = tmp_path / "page.png"
    with fitz.open(pdf) as doc:
        doc[0].get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(png))
    return png


def _relecture(tmp_path, avec_comparaison):
    point = {"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
             "valeur": "KGCB16", "colonne": "SIGNAL", "page": 1, "bornier": "B",
             "zone": {"niveau": "cellule", "boite": [0.1, 0.3, 0.6, 0.35]}}
    if avec_comparaison:
        point["zone_comparaison"] = {"niveau": "ligne", "boite": [0.1, 0.38, 0.9, 0.43]}
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({"version": 1, "document": "DOC",
                              "excel": str(tmp_path / "x.xlsx"), "points": [point]},
                             ensure_ascii=False), encoding="utf-8")
    return rm.Relecture(pj)


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique(avec_comparaison=False):
        png = _page_png(tmp_path)
        p = PageRelecture()
        qtbot.addWidget(p)
        p.definir_relecture(_relecture(tmp_path, avec_comparaison),
                            image_de_page=lambda pg: str(png))
        p.liste.setCurrentRow(0)
        return p
    return _fabrique


class TestVisuel:

    def test_legende_cellule_et_comparaison(self, page):
        texte = page(False).legende.text()
        assert "cellule douteuse" in texte and "ligne de comparaison" in texte

    def test_miniature_remplie(self, page):
        p = page(False)
        assert not p._mini_item.pixmap().isNull()

    def test_cadre_comparaison_bleu_quand_point_en_a_un(self, page):
        sans = page(False)
        cadres_sans = [it for it in sans._scene.items() if isinstance(it, QGraphicsRectItem)]
        avec = page(True)
        cadres_avec = [it for it in avec._scene.items() if isinstance(it, QGraphicsRectItem)]
        assert len(cadres_sans) == 1          # seulement la cellule douteuse
        assert len(cadres_avec) == 2          # cellule douteuse + ligne de comparaison
