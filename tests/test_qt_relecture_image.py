"""Retouches 2D (A6) — l'image du scan est fournie par la fenêtre, pas passée à la main.

Ouvrir la Relecture via FenetrePrincipale.ouvrir_relecture : l'image de la page est régénérée
depuis le PDF source (chemin dans l'enveloppe) dans un fil, puis affichée. PDF/points FABRIQUÉS.
"""
import json

import pytest

pytest.importorskip("PySide6")

import fitz  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import FenetrePrincipale  # noqa: E402


def _couple(tmp_path, avec_source=True):
    pdf = tmp_path / "doc.pdf"
    d = fitz.open()
    page = d.new_page(width=300, height=200)
    page.insert_text((40, 80), "BORNE 01 SIGNAL KGCB16")
    d.save(pdf)
    d.close()
    xlsx = tmp_path / "doc.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    ws["C3"] = "KGCB16"
    wb.save(xlsx)
    env = {"version": 1, "document": "DOC", "excel": str(xlsx), "modele": "Bornier standard",
           "source": str(pdf) if avec_source else "",
           "points": [{"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
                       "valeur": "KGCB16", "colonne": "SIGNAL", "page": 1, "bornier": "B",
                       "zone": {"niveau": "cellule", "boite": [0.1, 0.3, 0.6, 0.45]}}]}
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps(env, ensure_ascii=False), encoding="utf-8")
    return pj


@pytest.fixture
def fenetre(qtbot):
    creer_application([])
    f = FenetrePrincipale(fabrique_service=lambda *a, **k: None)
    qtbot.addWidget(f)
    return f


class TestImageParLaFenetre:

    def test_image_regeneree_du_pdf_est_affichee(self, fenetre, qtbot, tmp_path):
        pj = _couple(tmp_path, avec_source=True)
        fenetre.ouvrir_relecture(str(pj))   # pas d'image passée à la main
        vue = fenetre.page_relecture
        qtbot.waitUntil(lambda: not vue._pixmap_item.pixmap().isNull(), timeout=5000)
        assert not vue._pixmap_item.pixmap().isNull()

    def test_sans_source_message_sans_plantage(self, fenetre, tmp_path):
        pj = _couple(tmp_path, avec_source=False)
        fenetre.ouvrir_relecture(str(pj))
        vue = fenetre.page_relecture
        assert vue._pixmap_item.pixmap().isNull()
        assert vue.message_image.isVisibleTo(vue)
