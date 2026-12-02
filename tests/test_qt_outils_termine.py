"""Retouches 2D (C) — outils « Ensuite » de l'écran Terminé : fil de travail, copies seulement.

Le dispatch route chaque outil vers le code existant ; « Mettre en forme » écrit une COPIE, jamais
l'original ; l'audit résume les points ; la comparaison sans journal le dit. Données FABRIQUÉES.
"""
import json

import pytest

pytest.importorskip("PySide6")

from openpyxl import Workbook  # noqa: E402

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import FenetrePrincipale  # noqa: E402


def _couple(tmp_path):
    xlsx = tmp_path / "doc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    ws["A1"], ws["B1"], ws["C1"], ws["D1"] = "BORNE", "COULEUR", "SIGNAL", "JARRETIERES"
    ws["C2"] = "KGCB16"
    wb.save(xlsx)
    env = {"version": 1, "document": "DOC", "excel": str(xlsx), "source": str(tmp_path / "s.pdf"),
           "points": [{"id": "c0", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C2",
                       "page": 24, "bornier": "B"},
                      {"id": "p0", "etat": "a_voir", "sorte": "page_degradee",
                       "cellule_excel": None, "page": 40, "bornier": "B"}]}
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps(env, ensure_ascii=False), encoding="utf-8")
    return pj, xlsx


@pytest.fixture
def fenetre(qtbot, tmp_path):
    creer_application([])
    f = FenetrePrincipale(fabrique_service=lambda *a, **k: None)
    qtbot.addWidget(f)
    f._couple = _couple(tmp_path)
    f._chemin_points_courant = str(f._couple[0])
    f._excel_courant = str(f._couple[1])
    return f


class TestFormater:

    def test_formater_ecrit_une_copie_jamais_l_original(self, fenetre, monkeypatch):
        vus = {}

        def _faux_reformat(entree, sortie, **kw):
            vus["entree"], vus["sortie"] = entree, sortie
            from openpyxl import Workbook as _W
            _W().save(sortie)   # écrit la COPIE
            return 3
        monkeypatch.setattr("generer_classeur.reformatter_excel", _faux_reformat)
        avant = (fenetre._couple[1]).read_bytes()
        texte = fenetre._travail_outil("formater")()
        assert str(vus["sortie"]).endswith("_mise_en_forme.xlsx")
        assert str(vus["entree"]) == fenetre._excel_courant      # lit l'original
        assert str(vus["sortie"]) != fenetre._excel_courant      # écrit ailleurs
        assert (fenetre._couple[1]).read_bytes() == avant        # original intact
        assert "Mise en forme" in texte

    def test_formater_sans_excel_rien(self, fenetre):
        fenetre._excel_courant = None
        assert fenetre._travail_outil("formater") is None


class TestAuditer:

    def test_auditer_resume_les_points(self, fenetre):
        texte = fenetre._travail_outil("auditer")()
        assert "1 cellule(s)" in texte
        assert "1 page(s)" in texte


class TestComparer:

    def test_comparer_sans_journal_le_dit(self, fenetre, tmp_path):
        (tmp_path / "s.pdf").write_bytes(b"%PDF-1.4")   # source présent, pas de journal
        texte = fenetre._travail_outil("comparer")()
        assert "journal" in texte.lower()


class TestDispatch:

    def test_outil_demande_affiche_un_resultat(self, fenetre, qtbot):
        fenetre.page_termine.outil_demande.emit("auditer")
        qtbot.waitUntil(lambda: "cellule" in fenetre.page_termine.resultat_outil.text(),
                        timeout=3000)
        assert "cellule" in fenetre.page_termine.resultat_outil.text()
