"""Retouches 2D (A9, A10) — compteur mis à jour à FIN et écran « Ouvrir un document à relire ».

Points FABRIQUÉS (aucune donnée client).
"""
import json

import pytest

pytest.importorskip("PySide6")

import evenements as ev  # noqa: E402
import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import FenetrePrincipale  # noqa: E402
from trios_qt.page_relecture import PageRelecture  # noqa: E402


def _points_json(tmp_path, cellules_a_voir=2, cellules_traitees=1, page_points=1):
    pts = []
    for i in range(cellules_a_voir):
        pts.append({"id": f"c{i}", "etat": "a_voir", "sorte": "qualite",
                    "cellule_excel": f"C{i + 1}", "valeur": "X", "colonne": "SIGNAL",
                    "page": 24 + i, "bornier": "B"})
    for i in range(cellules_traitees):
        pts.append({"id": f"t{i}", "etat": "garde", "sorte": "qualite",
                    "cellule_excel": f"D{i + 1}", "valeur": "Y", "colonne": "JARRETIERES",
                    "page": 30 + i, "bornier": "B"})
    for i in range(page_points):
        pts.append({"id": f"p{i}", "etat": "a_voir", "sorte": "page_degradee",
                    "cellule_excel": None, "page": 40 + i, "bornier": "B"})
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({"version": 1, "document": "DOC", "excel": str(tmp_path / "x.xlsx"),
                              "modele": "Bornier standard", "points": pts}, ensure_ascii=False),
                  encoding="utf-8")
    return pj


class TestCompteurCellules:

    def test_compter_a_voir_cellules_ignore_pages_et_traites(self, tmp_path):
        pj = _points_json(tmp_path, cellules_a_voir=2, cellules_traitees=1, page_points=3)
        assert rm.compter_a_voir_cellules(pj) == 2
        assert rm.Relecture(pj).a_voir_cellules() == 2

    def test_fin_de_conversion_met_a_jour_le_compteur(self, qtbot, tmp_path):
        creer_application([])
        f = FenetrePrincipale(fabrique_service=lambda *a, **k: None)
        qtbot.addWidget(f)
        pj = _points_json(tmp_path, cellules_a_voir=2, cellules_traitees=1, page_points=1)
        f._sur_evenement_fenetre(ev.Evenement(type=ev.FIN, points=str(pj)))
        assert f.pastilles["nav_relecture"].text() == "2"


class TestEcranVide:

    @pytest.fixture
    def page(self, qtbot):
        creer_application([])
        p = PageRelecture()
        qtbot.addWidget(p)
        p.show()
        return p

    def test_ecran_vide_montre_le_bouton_ouvrir(self, page):
        assert page.bouton_ouvrir.isVisibleTo(page)

    def test_apres_chargement_contenu_visible(self, page, tmp_path):
        page.definir_relecture(rm.Relecture(_points_json(tmp_path)))
        assert page.liste.isVisibleTo(page)
        assert not page.bouton_ouvrir.isVisibleTo(page)


class TestResolution:

    def test_points_pour_excel_et_json(self, tmp_path):
        pj = _points_json(tmp_path)
        assert rm.points_pour(pj) == pj
        xlsx = tmp_path / "doc.xlsx"
        xlsx.write_bytes(b"")
        assert rm.points_pour(xlsx) == pj   # frère <nom>_points.json
        assert rm.points_pour(tmp_path / "absent.xlsx") is None
