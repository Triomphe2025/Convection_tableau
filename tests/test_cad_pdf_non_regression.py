"""Retouches 2F-bis B4 — non-régression du DXF d'un PDF raster après R4 (dpi_rendu_pdf).

R4 a remplacé la formule de DPI en ligne de _vectorize_pdf_raster par dpi_rendu_pdf. On prouve que
le DXF d'un PDF raster n'a pas changé : la signature (type + calque + points LWPOLYLINE arrondis)
d'un PDF raster fabriqué est identique à celle produite par main. Le hash ci-dessous a été relevé
sur un worktree de main (c75b04f) avec le même PDF ; current donne le même.
"""
import hashlib
import json
from pathlib import Path

import pytest

pytest.importorskip("fitz")
np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("scipy")

from cad import convert_to_dxf, detect_source_mode  # noqa: E402

# Signature figée relevée sur main (c75b04f) pour le PDF raster fabriqué ci-dessous.
HASH_MAIN = "873a15d4d5615309"
NB_MAIN = 2


def _fabriquer_pdf(chemin: Path) -> None:
    import fitz
    h, w = 300, 400
    arr = np.full((h, w), 255, dtype=np.uint8)
    arr[40:44, 40:360] = 0            # ligne horizontale
    arr[40:260, 198:202] = 0          # ligne verticale
    for i in range(200):              # diagonale
        if 60 + i < h and 80 + i < w:
            arr[60 + i, 80 + i] = 0
    pix = fitz.Pixmap(fitz.csGRAY, fitz.IRect(0, 0, w, h), False)
    pix.set_rect(fitz.IRect(0, 0, w, h), bytes(arr.tobytes()))
    doc = fitz.open()
    page = doc.new_page(width=w, height=h)
    page.insert_image(fitz.Rect(0, 0, w, h), pixmap=pix)
    doc.save(str(chemin))
    doc.close()


def _signature(dxf_path: Path):
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    sig = []
    for e in doc.modelspace():
        pts = ""
        if e.dxftype() == "LWPOLYLINE":
            pts = ";".join(f"{round(x, 2)},{round(y, 2)}" for x, y, *_ in e.get_points())
        sig.append((e.dxftype(), e.dxf.layer, pts))
    return sorted(sig)


class TestPdfRasterNonRegression:

    def test_pdf_raster_route_bien_par_le_pipeline_raster(self, tmp_path):
        pdf = tmp_path / "raster.pdf"
        _fabriquer_pdf(pdf)
        assert detect_source_mode(pdf, page_index=0) == "raster"   # passe par dpi_rendu_pdf

    def test_dxf_identique_a_main(self, tmp_path):
        pdf = tmp_path / "raster.pdf"
        _fabriquer_pdf(pdf)
        dxf = convert_to_dxf(pdf, tmp_path, on_log=lambda *a, **k: None)
        sig = _signature(Path(dxf))
        h = hashlib.sha256(json.dumps(sig).encode()).hexdigest()[:16]
        assert len(sig) == NB_MAIN
        assert h == HASH_MAIN, f"DXF du PDF raster différent de main ({h} != {HASH_MAIN})"
