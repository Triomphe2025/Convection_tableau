"""Phase Qualité Plans étape 0 — DXF à l'endroit (pas de miroir vertical).

Le moteur avancé (vectorizer) construisait mm = pixels × scale SANS inverser y → DXF retourné de
haut en bas. On dessine du contenu uniquement dans le QUART HAUT de l'image : dans un DXF à
l'endroit (y vers le haut), il doit ressortir dans la MOITIÉ HAUTE. Garde-fous : le moteur
classique (raster_tif_extractor) et le chemin PDF vectoriel, déjà corrects, le restent.
"""
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("scipy")
from PIL import Image, ImageDraw  # noqa: E402

DPI = 150
H_PX = 320
W_PX = 440
H_MM = H_PX * 25.4 / DPI


def _tif_contenu_en_haut(chemin: Path) -> None:
    im = Image.new("L", (W_PX, H_PX), 255)
    d = ImageDraw.Draw(im)
    # Tout le dessin dans le quart HAUT (petites lignes = petit y image).
    d.line([(40, 30), (260, 30)], fill=0, width=3)
    d.line([(40, 30), (40, 70)], fill=0, width=3)
    d.line([(40, 70), (180, 30)], fill=0, width=3)
    im.save(str(chemin), dpi=(DPI, DPI))


def _ys_du_dxf(dxf_path: Path):
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    ys = []
    for e in doc.modelspace():
        if e.dxf.layer == "CADRES":        # le cadre va de y=0 à y=h : non représentatif
            continue
        t = e.dxftype()
        if t == "LWPOLYLINE":
            ys += [y for _x, y, *_ in e.get_points()]
        elif t == "SPLINE":
            ys += [p[1] for p in e.control_points]
        elif t == "LINE":
            ys += [e.dxf.start[1], e.dxf.end[1]]
    return [y for y in ys if y is not None]


class TestOrientationMoteurAvance:

    def test_contenu_en_haut_ressort_en_haut(self, tmp_path):
        from cad import convert_to_dxf
        tif = tmp_path / "haut.tif"
        _tif_contenu_en_haut(tif)
        dxf = convert_to_dxf(tif, tmp_path, on_log=lambda *a, **k: None)
        ys = _ys_du_dxf(Path(dxf))
        assert ys, "aucune entité produite"
        # Dessin dans le quart haut → toutes les entités au-dessus de la moitié de la page.
        assert min(ys) > H_MM * 0.5, f"DXF à l'envers : y min {min(ys):.1f} < {H_MM*0.5:.1f}"


class TestOrientationMoteurClassique:

    def test_classique_pas_de_miroir(self, tmp_path):
        from cad.raster_tif_extractor import extract_raster_tif
        tif = tmp_path / "haut.tif"
        _tif_contenu_en_haut(tif)
        doc = extract_raster_tif(tif, None, on_log=lambda *a, **k: None)
        ys = []
        for p in doc.pages:
            for e in p.entities:
                for x, y in e.geometry.get("points", []):
                    ys.append(y)
        assert ys and min(ys) > H_MM * 0.5, "moteur classique à l'envers"

    def test_mode_expert_route_vers_le_classique(self, tmp_path):
        # params moteur=classique → ancien pipeline (pas de SPLINE), à l'endroit.
        import ezdxf
        from cad import convert_to_dxf
        tif = tmp_path / "haut.tif"
        _tif_contenu_en_haut(tif)
        dxf = convert_to_dxf(tif, tmp_path, params={"moteur": "classique"},
                             on_log=lambda *a, **k: None)
        doc = ezdxf.readfile(str(dxf))
        types = {e.dxftype() for e in doc.modelspace() if e.dxf.layer != "CADRES"}
        assert "SPLINE" not in types                 # signature du moteur classique (polylignes)
        assert min(_ys_du_dxf(Path(dxf))) > H_MM * 0.5   # à l'endroit


class TestOrientationPdfVectoriel:

    def test_pdf_vectoriel_pas_de_miroir(self, tmp_path):
        import fitz
        from cad import convert_to_dxf, detect_source_mode
        pdf = tmp_path / "vec.pdf"
        doc = fitz.open()
        page = doc.new_page(width=W_PX, height=H_PX)
        # ≥ 5 traits vectoriels dans le quart HAUT (y PDF petit = haut) → classé « vector ».
        for i in range(6):
            page.draw_line(fitz.Point(40, 25 + 5 * i), fitz.Point(260, 25 + 5 * i), width=2)
        doc.save(str(pdf))
        doc.close()
        assert detect_source_mode(pdf, 0) == "vector"      # on exerce bien le chemin vectoriel
        out = convert_to_dxf(pdf, tmp_path, on_log=lambda *a, **k: None)
        ys = _ys_du_dxf(Path(out))
        ph_mm = H_PX * 25.4 / 72.0          # page PDF en points → mm
        assert ys and min(ys) > ph_mm * 0.5, "PDF vectoriel à l'envers"
