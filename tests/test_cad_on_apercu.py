"""Retouches 2F-bis B2 — rappel on_apercu(etape, image) du pipeline, DXF strictement identique.

on_apercu (défaut None) reçoit l'image réduite de trois étapes (nettoyage, séparation texte,
squelette) pour l'aperçu en direct. Quand il est None, rien ne change : le DXF produit est
identique. Vrai pipeline sur un petit TIF fabriqué.
"""
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("scipy")
from PIL import Image, ImageDraw  # noqa: E402

from cad import convert_to_dxf  # noqa: E402
from config import Config  # noqa: E402


def _tif(chemin: Path) -> None:
    img = Image.new("L", (420, 280), 255)
    d = ImageDraw.Draw(img)
    d.line([(40, 40), (200, 40)], fill=0, width=3)
    d.line([(40, 60), (160, 180)], fill=0, width=3)
    d.ellipse([220, 60, 300, 140], outline=0, width=3)
    img.save(str(chemin), dpi=(150, 150))


def _signature(dxf_path: Path):
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    sig = []
    for e in doc.modelspace():
        sig.append((e.dxftype(), e.dxf.layer))
    return sorted(sig)


class TestOnApercu:

    def test_etapes_recues_en_images_reduites(self, tmp_path):
        tif = tmp_path / "p.tif"
        _tif(tif)
        recus = []
        convert_to_dxf(tif, tmp_path, on_apercu=lambda etape, img: recus.append((etape, img)),
                       on_log=lambda *a, **k: None)
        etapes = [e for e, _ in recus]
        assert "pretraitement" in etapes      # image nettoyée
        assert "separation" in etapes          # zones de texte
        assert "squelettisation" in etapes     # squelette
        for _, img in recus:
            assert img.ndim == 2                                   # image en niveaux de gris
            assert max(img.shape) <= Config.CAD_APERCU_MAX_PX      # réduite au plafond d'aperçu

    def test_dxf_identique_avec_ou_sans_apercu(self, tmp_path):
        tif = tmp_path / "p.tif"
        _tif(tif)
        a = tmp_path / "sans"
        b = tmp_path / "avec"
        a.mkdir()
        b.mkdir()
        d1 = convert_to_dxf(tif, a, on_log=lambda *x, **k: None)
        d2 = convert_to_dxf(tif, b, on_apercu=lambda *x: None, on_log=lambda *x, **k: None)
        assert _signature(Path(d1)) == _signature(Path(d2))   # DXF inchangé par l'aperçu
