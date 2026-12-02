"""Retouches 2D (A1-A4) — écriture par l'écran Relecture, relue avec openpyxl.

Chaque test passe PAR L'ÉCRAN (on tape dans les champs, on clique / tape une touche) puis relit le
classeur. Couple Excel + points.json FABRIQUÉ (aucune donnée client).
"""
import json

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

pytest.importorskip("PySide6")

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402

_ORANGE = "FFC7CE"


def _couple(tmp_path, commentaire=None, fond_voisin=None):
    xlsx = tmp_path / "doc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    # Ligne 3 complète : BORNE/COULEUR/SIGNAL/JARRETIERES ; SIGNAL (C3) est la cellule douteuse.
    ws["A3"], ws["B3"], ws["C3"], ws["D3"] = "01", "ROUGE", "KGCB16", "J1"
    ws["C3"].fill = PatternFill("solid", fgColor=_ORANGE)
    if commentaire:
        ws["C3"].comment = Comment(commentaire, "TriosSeconverter")
    if fond_voisin:
        ws["B3"].fill = PatternFill("solid", fgColor=fond_voisin)
    wb.save(xlsx)
    points = {"version": 1, "document": "DOC", "excel": str(xlsx), "modele": "Bornier standard",
              "points": [
                  {"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
                   "valeur": "KGCB16", "suggestion": "KGBG16", "colonne": "SIGNAL", "page": 24,
                   "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère",
                   "confiance": 96, "zone": None}]}
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps(points, ensure_ascii=False), encoding="utf-8")
    return pj, xlsx


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique(**kw):
        p = PageRelecture()
        qtbot.addWidget(p)
        p._couple = _couple(tmp_path, **kw)
        p.definir_relecture(rm.Relecture(p._couple[0]))
        p.liste.setCurrentRow(0)
        return p
    return _fabrique


class TestValeurTapee:

    def test_valeur_tapee_devient_corrige_et_est_ecrite(self, page):
        p = page()
        p._champs["SIGNAL"].setText("X")
        p.garder()
        assert p._relecture.point("C3")["etat"] == "corrige"
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C3"].value == "X"

    def test_autre_cellule_de_la_ligne_modifiee_est_ecrite(self, page):
        p = page()
        p._champs["BORNE"].setText("09")
        p.garder()
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["A3"].value == "09"

    def test_sans_modification_reste_garde_valeur_inchangee(self, page):
        p = page()
        p.garder()
        assert p._relecture.point("C3")["etat"] == "garde"
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C3"].value == "KGCB16"


class TestGardeFou:

    def test_cellule_modifiee_a_la_main_non_ecrite_et_a_voir(self, page):
        p = page()
        # L'utilisateur a retouché l'Excel entre-temps : la cellule ne porte plus la valeur lue.
        wb = load_workbook(p._couple[1])
        wb["Borniers"]["C3"] = "AUTRE"
        wb.save(p._couple[1])
        p._champs["SIGNAL"].setText("X")
        p.garder()
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert ws["C3"].value == "AUTRE"                      # jamais écrasée
        assert p._relecture.point("C3")["etat"] == "a_voir"   # laissé à voir
        assert p.message_image.isVisibleTo(p)                 # signalé à l'écran


class TestCommentaire:

    def test_commentaire_existant_conserve_et_complete_garde(self, page):
        p = page(commentaire="coquille O/0")
        p.garder()
        p.enregistrer()
        c = load_workbook(p._couple[1])["Borniers"]["C3"].comment
        assert "coquille O/0" in c.text
        assert "Relu le" in c.text and "gardé" in c.text

    def test_commentaire_corrige_mentionne_la_valeur_dorigine(self, page):
        p = page()
        p._champs["SIGNAL"].setText("Z")
        p.garder()
        p.enregistrer()
        c = load_workbook(p._couple[1])["Borniers"]["C3"].comment
        assert "corrigé" in c.text and "KGCB16" in c.text


class TestFond:

    def test_cellule_traitee_reprend_le_fond_de_la_ligne(self, page):
        p = page(fond_voisin="FFFFFF")
        p.garder()
        p.enregistrer()
        ws = load_workbook(p._couple[1])["Borniers"]
        assert str(ws["C3"].fill.fgColor.rgb).endswith("FFFFFF")   # fond du voisin, pas orange
