"""Retouches 2D-bis (point 1) — deux points sur la même ligne, par l'écran.

On n'écrit, pour un point, que les cellules modifiées dans CE point ; jamais la cellule d'un autre
point (sa décision à lui compte). Scénario exact du bug, l'ordre inverse, puis les deux corrigées.
Couple Excel + points.json FABRIQUÉ (aucune donnée client).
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
    # Ligne 5 : BORNE/COULEUR/SIGNAL/JARRETIERES ; C5 (SIGNAL) et D5 (JARRETIERES) sont 2 points.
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


class TestDeuxPointsMemeLigne:

    def test_c5_corrige_puis_garder_d5_ne_revient_pas(self, page):
        p = page()
        p._champs["SIGNAL"].setText("CORR1")   # C5 corrigé
        p.garder()                             # avance automatiquement sur D5
        p.garder()                             # D5 gardé
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C5"].value == "CORR1"       # ne revient PAS à WRONG1
        assert ws["D5"].value == "WRONG2"
        assert p._relecture.point("C5")["etat"] == "corrige"
        assert p._relecture.point("D5")["etat"] == "garde"

    def test_ordre_inverse_d5_puis_c5(self, page):
        p = page()
        p.liste.setCurrentRow(1)               # D5 d'abord
        p.garder()                             # D5 gardé
        p.liste.setCurrentRow(0)
        p._champs["SIGNAL"].setText("CORR1")   # C5 corrigé ensuite
        p.garder()
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C5"].value == "CORR1"       # D5 (gardé) n'a pas réécrit C5
        assert ws["D5"].value == "WRONG2"

    def test_les_deux_corrigees(self, page):
        p = page()
        p._champs["SIGNAL"].setText("CORR1")
        p.garder()
        p._champs["JARRETIERES"].setText("CORR2")
        p.garder()
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C5"].value == "CORR1"
        assert ws["D5"].value == "CORR2"

    def test_propriete_bloque_ecriture_cellule_dun_autre_point(self, page):
        # La propriété seule protège : sur D5 l'utilisateur touche AUSSI le champ SIGNAL (C5).
        p = page()
        p._champs["SIGNAL"].setText("CORR1")       # décision propre de C5
        p.garder()
        p._champs["SIGNAL"].setText("SALETE")      # saisie parasite dans la cellule de C5
        p._champs["JARRETIERES"].setText("CORR2")
        p.garder()                                 # décision de D5
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C5"].value == "CORR1"           # D5 n'écrit pas la cellule de C5
        assert ws["D5"].value == "CORR2"


class TestFondAvecPointVoisin:

    def test_cellule_corrigee_ne_garde_pas_lorange_du_point_voisin(self, page):
        # C5 et D5 sont orange (2 points) ; A5/B5 ne sont pas colorées. Après correction, C5 ne
        # doit pas « reprendre » l'orange de D5 : une cellule d'un autre point n'est pas normale.
        p = page()
        p._champs["SIGNAL"].setText("CORR1")
        p.garder()                 # C5 corrigé → avance sur D5
        p.garder()                 # D5 gardé
        p.enregistrer()
        fond = load_workbook(p._couple[1])["Borniers"]["C5"].fill
        assert not (fond and fond.patternType)   # plus d'orange (aucun voisin NORMAL coloré)


def _simple(tmp_path):
    xlsx = tmp_path / "simple.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    ws["A5"], ws["B5"], ws["C5"], ws["D5"] = "01", "NOIR", "WRONG1", "J1"
    ws["C5"].fill = PatternFill("solid", fgColor=_ORANGE)
    wb.save(xlsx)
    pts = [{"id": "C5", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C5",
            "valeur": "WRONG1", "suggestion": "RIGHT1", "colonne": "SIGNAL", "page": 24,
            "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère", "confiance": 96,
            "zone": None}]
    pj = tmp_path / "simple_points.json"
    pj.write_text(json.dumps({"version": 1, "document": "DOC", "excel": str(xlsx),
                              "modele": "Bornier standard", "points": pts},
                             ensure_ascii=False), encoding="utf-8")
    return pj, xlsx


class TestDiffDecisif:

    def test_cellule_non_touchee_non_reecrite_avec_valeur_perimee(self, qtbot, tmp_path):
        # Le diff seul protège : BORNE (non touchée) ne doit pas écraser une valeur changée depuis.
        creer_application([])
        pj, xlsx = _simple(tmp_path)
        p = PageRelecture()
        qtbot.addWidget(p)
        p.definir_relecture(rm.Relecture(pj))
        p.liste.setCurrentRow(0)                   # BORNE affichée = « 01 »
        wb = load_workbook(xlsx)                    # l'Excel change après l'affichage
        wb["Borniers"]["A5"] = "02"
        wb.save(xlsx)
        p._champs["SIGNAL"].setText("CORR1")       # seule la cellule douteuse est modifiée
        p.garder()
        p.enregistrer()
        ws = load_workbook(xlsx)["Borniers"]
        assert ws["A5"].value == "02"              # pas réécrite avec le « 01 » périmé
        assert ws["C5"].value == "CORR1"
