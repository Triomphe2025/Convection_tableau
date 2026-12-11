"""Phase Qualité Plans étape 0-bis — séparation texte/géométrie vectorisée, identique au pixel.

La boucle par composante (O(composantes × taille image)) est remplacée par un tri vectorisé. On
fige l'ancienne boucle comme RÉFÉRENCE et on vérifie que la nouvelle sépare au pixel près, y
compris pour une composante dont le plus grand côté est EXACTEMENT au seuil. Le DXF d'un TIF
fabriqué reste identique à l'ancienne implémentation (donc à main, qui porte la même boucle).
"""
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
pytest.importorskip("scipy")

from cad.raster_tif_extractor import _separate_text_geometry  # noqa: E402


def _ancienne_separation(binary, dpi, text_max_dim_mm=7.62):
    # Copie FIGÉE de la boucle d'origine (référence du test) — ne pas « optimiser ».
    text_max_dim_px = int(text_max_dim_mm * dpi / 25.4)
    n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(binary, connectivity=8)
    geom = np.zeros_like(binary)
    text = np.zeros_like(binary)
    for lbl in range(1, n_labels):
        w = stats[lbl, cv2.CC_STAT_WIDTH]
        h = stats[lbl, cv2.CC_STAT_HEIGHT]
        mask = (labels == lbl).astype(np.uint8) * 255
        if max(w, h) < text_max_dim_px:
            text = cv2.bitwise_or(text, mask)
        else:
            geom = cv2.bitwise_or(geom, mask)
    return geom, text


def _image_composantes_variees():
    # dpi=200, mm=7.62 → seuil = 60 px. Composantes non jointives de tailles variées.
    img = np.zeros((220, 240), dtype=np.uint8)
    img[10:15, 10:15] = 255        # 5×5 → texte
    img[10:40, 100:180] = 255      # 30×80 → géométrie
    img[100:120, 100:160] = 255    # 20×60 → plus grand côté = 60 (AU SEUIL) → géométrie
    img[150:160, 10:69] = 255      # 10×59 → plus grand côté = 59 → texte
    return img


class TestSeparationVectorisee:

    def test_masques_identiques_au_pixel(self):
        img = _image_composantes_variees()
        geom, text = _separate_text_geometry(img, dpi=200.0)
        geom_ref, text_ref = _ancienne_separation(img, dpi=200.0)
        assert np.array_equal(geom, geom_ref)
        assert np.array_equal(text, text_ref)

    def test_composante_au_seuil_va_en_geometrie(self):
        # Plus grand côté exactement 60 px (seuil) → géométrie (comparaison < stricte).
        img = _image_composantes_variees()
        geom, text = _separate_text_geometry(img, dpi=200.0)
        assert geom[110, 130] == 255 and text[110, 130] == 0     # la 20×60 est géométrie
        assert text[155, 40] == 255 and geom[155, 40] == 0       # la 10×59 est texte

    def test_image_vide(self):
        img = np.zeros((40, 40), dtype=np.uint8)
        geom, text = _separate_text_geometry(img, dpi=200.0)
        assert geom.sum() == 0 and text.sum() == 0               # fond seul : rien


def _tif(chemin: Path) -> None:
    from PIL import Image, ImageDraw
    im = Image.new("L", (420, 280), 255)
    d = ImageDraw.Draw(im)
    d.line([(40, 40), (200, 40)], fill=0, width=3)
    d.line([(40, 60), (160, 180)], fill=0, width=3)
    d.ellipse([220, 60, 300, 140], outline=0, width=3)
    d.text((60, 210), "AB12", fill=0)        # petit texte → composantes « texte »
    im.save(str(chemin), dpi=(150, 150))


def _signature(dxf_path: Path):
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    return sorted((e.dxftype(), e.dxf.layer) for e in doc.modelspace())


class TestDxfInchange:

    def test_dxf_identique_a_l_ancienne_separation(self, tmp_path, monkeypatch):
        import cad.raster_tif_extractor as rti
        from cad import convert_to_dxf
        tif = tmp_path / "p.tif"
        _tif(tif)
        a = tmp_path / "ancienne"
        b = tmp_path / "nouvelle"
        a.mkdir()
        b.mkdir()
        monkeypatch.setattr(rti, "_separate_text_geometry", _ancienne_separation)
        d_old = convert_to_dxf(tif, a, on_log=lambda *x, **k: None)
        sig_old = _signature(Path(d_old))
        monkeypatch.undo()
        d_new = convert_to_dxf(tif, b, on_log=lambda *x, **k: None)
        sig_new = _signature(Path(d_new))
        assert sig_new == sig_old        # vectorisé == boucle d'origine (== main)
