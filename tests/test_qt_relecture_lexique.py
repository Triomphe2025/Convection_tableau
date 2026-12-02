"""Retouches 2D (A8) — « Retenir dans le lexique » sur Garder comme sur Corriger.

Vérifie que l'écran appelle le rappel du lexique avec (colonne, valeur lue, valeur retenue) quand
la case est cochée, et que retenir_forme ajoute bien la forme au lexique (relu par le lexique).
Données FABRIQUÉES.
"""
import json

import pytest

pytest.importorskip("PySide6")

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402


def _points(tmp_path, suggestion="KGBG16"):
    xlsx = tmp_path / "doc.xlsx"
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    ws["C3"] = "KGCB16"
    wb.save(xlsx)
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({
        "version": 1, "document": "DOC", "excel": str(xlsx), "modele": "Bornier standard",
        "points": [{"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
                    "valeur": "KGCB16", "suggestion": suggestion, "colonne": "SIGNAL",
                    "page": 24, "bornier": "AG16R", "zone": None}]}, ensure_ascii=False),
        encoding="utf-8")
    return pj


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique():
        p = PageRelecture()
        qtbot.addWidget(p)
        p._appels = []
        p.definir_relecture(rm.Relecture(_points(tmp_path)),
                            retenir_lexique=lambda *a: p._appels.append(a))
        p.liste.setCurrentRow(0)
        return p
    return _fabrique


class TestRetenirLexique:

    def test_garder_coche_appelle_avec_colonne_lue_retenue(self, page):
        p = page()
        p.case_lexique.setChecked(True)
        p.garder()
        assert p._appels == [("SIGNAL", "KGCB16", "KGCB16")]

    def test_remplacer_coche_retient_la_suggestion(self, page):
        p = page()
        p.case_lexique.setChecked(True)
        p.remplacer()
        assert p._appels == [("SIGNAL", "KGCB16", "KGBG16")]

    def test_non_coche_n_appelle_pas(self, page):
        p = page()
        p.case_lexique.setChecked(False)
        p.garder()
        assert p._appels == []


class TestRetenirForme:

    def test_retenir_forme_ajoute_au_lexique(self, tmp_path):
        from lexique_reference import charger_lexique, retenir_forme
        retenir_forme("SIGNAL", "OCFSCS", "OCFSCS", dossier=tmp_path)
        formes = charger_lexique(tmp_path)
        assert "OCFSCS" in formes
