"""Retouches 2F R3/R4 — repère d'aperçu d'un scan (cad.repere_scan) et DPI adaptatif partagé.

repere_scan rend le MÊME raster que le pipeline (TIF natif ; PDF rendu au DPI de dpi_rendu_pdf,
source unique partagée avec _vectorize_pdf_raster) et donne de quoi mapper mm → pixels. Fichiers
fabriqués, sans vectorisation réelle.
"""
from pathlib import Path

import pytest

pytest.importorskip("PIL")
pytest.importorskip("fitz")

from cad import dpi_rendu_pdf, repere_scan  # noqa: E402


class TestDpiAdaptatif:

    def test_grande_page_rendue_a_plus_bas_dpi(self):
        a4 = dpi_rendu_pdf(595, 842)            # A4 : DPI cible plein
        panorama = dpi_rendu_pdf(6000, 3000)    # grande page : réduite pour tenir sous MAX_MPX
        assert a4 > panorama >= 60              # plancher 60 DPI

    def test_jamais_sous_60_dpi(self):
        assert dpi_rendu_pdf(20000, 20000) == 60.0


class TestRepereTif:

    def test_image_native_et_scale(self, tmp_path):
        from PIL import Image
        p = tmp_path / "scan.tif"
        Image.new("L", (300, 200), 255).save(str(p), dpi=(150, 150))
        r = repere_scan(p)
        assert r["image_path"] == str(p)                 # on affiche le TIF lui-même
        assert (r["w_px"], r["h_px"]) == (300, 200)       # pleine résolution
        assert abs(r["scale"] - 25.4 / 150) < 1e-9        # mm/px
        assert r["dpi"] == 150.0
        assert r["y_vers_haut"] is False                  # mm = px*scale, y vers le bas

    def test_dpi_absent_vaut_200(self, tmp_path):
        from PIL import Image
        p = tmp_path / "sans_dpi.png"
        Image.new("L", (100, 100), 255).save(str(p))      # PNG sans métadonnée DPI
        r = repere_scan(p)
        assert r["dpi"] == 200.0 and abs(r["scale"] - 25.4 / 200) < 1e-9


class TestReperePdf:

    def test_pdf_rendu_au_dpi_du_pipeline(self, tmp_path):
        import fitz
        doc = fitz.open()
        doc.new_page(width=595, height=842)               # A4 en points
        pdf = tmp_path / "plan.pdf"
        doc.save(str(pdf))
        doc.close()
        r = repere_scan(pdf, dossier_rendu=tmp_path)
        dpi = dpi_rendu_pdf(595, 842)
        assert abs(r["dpi"] - dpi) < 1e-9                 # même résolution que le pipeline (R4)
        assert abs(r["w_px"] - 595 * dpi / 72.0) <= 1     # px du rendu fitz (arrondi ± 1)
        assert abs(r["h_px"] - 842 * dpi / 72.0) <= 1
        assert abs(r["scale"] - 25.4 / dpi) < 1e-9
        img = Path(r["image_path"])
        assert img.exists() and img.suffix == ".png"      # une image est bien rendue derrière
        assert r["y_vers_haut"] is False
