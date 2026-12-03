"""Retouches 2D-bis (point 2) — enregistrer plusieurs fois, par l'écran.

Un point déjà écrit n'est plus retraité : pas de 2e ligne « Relu le… », le garde-fou ne le repasse
pas « À voir ». Couple Excel + points.json FABRIQUÉ (aucune donnée client).
"""
import json

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill

pytest.importorskip("PySide6")

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402

_ORANGE = "FFC7CE"


def _couple(tmp_path):
    xlsx = tmp_path / "doc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    ws["A5"], ws["B5"], ws["C5"], ws["D5"] = "05", "NOIR", "WRONG1", "WRONG2"
    ws["C5"].fill = PatternFill("solid", fgColor=_ORANGE)
    ws["D5"].fill = PatternFill("solid", fgColor=_ORANGE)
    wb.save(xlsx)
    pts = [
        {"id": "C5", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C5",
         "valeur": "WRONG1", "suggestion": "RIGHT1", "colonne": "SIGNAL", "page": 24,
         "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère", "confiance": 96,
         "zone": None},
        {"id": "D5", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "D5",
         "valeur": "WRONG2", "suggestion": None, "colonne": "JARRETIERES", "page": 24,
         "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère", "confiance": 96,
         "zone": None},
    ]
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({"version": 1, "document": "DOC", "excel": str(xlsx),
                              "modele": "Bornier standard", "points": pts},
                             ensure_ascii=False), encoding="utf-8")
    return pj, xlsx


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique():
        p = PageRelecture()
        qtbot.addWidget(p)
        p._couple = _couple(tmp_path)
        p.definir_relecture(rm.Relecture(p._couple[0]))
        p.liste.setCurrentRow(0)
        return p
    return _fabrique


class TestEnregistrerPlusieursFois:

    def test_point_deja_ecrit_non_retraite(self, page):
        p = page()
        p._champs["SIGNAL"].setText("CORR1")
        p.garder()                 # C5 corrigé (avance sur D5)
        p.enregistrer()            # écrit C5
        p.garder()                 # D5 gardé
        p.enregistrer()            # écrit D5 ; C5 ne doit PAS repasser « À voir »
        p.enregistrer()            # rien de neuf
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C5"].value == "CORR1"
        assert ws["D5"].value == "WRONG2"
        assert p._relecture.point("C5")["etat"] == "corrige"
        assert p._relecture.point("D5")["etat"] == "garde"
        c5 = ws["C5"].comment.text
        d5 = ws["D5"].comment.text
        assert c5.count("Relu le") == 1          # une seule ligne « Relu le… »
        assert d5.count("Relu le") == 1
