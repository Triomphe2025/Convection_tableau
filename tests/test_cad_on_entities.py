"""Phase 2F F4 — callback on_entities du pipeline DXF (tracé progressif).

Quand on_entities est fourni, le pipeline émet des paquets [(calque, [(x, y), …]), …] pendant
l'étape vecteurs, et le DXF produit reste STRICTEMENT identique à celui sans callback (le callback
n'altère rien). Raster minuscule fabriqué, dossiers isolés.
"""
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from cad import convert_to_dxf


def _raster(chemin):
    # Traits INTÉRIEURS (pas le cadre) → entités GEOMETRIE via la vectorisation (squelette).
    arr = np.ones((160, 200), dtype=np.uint8) * 255
    arr[40:120, 60] = 0            # trait vertical
    arr[80, 40:160] = 0            # trait horizontal
    for k in range(60):
        arr[40 + k, 90 + k] = 0    # trait diagonal
    Image.fromarray(arr).save(chemin)
    return chemin


def _stats(dxf):
    import ezdxf
    ms = ezdxf.readfile(str(dxf)).modelspace()
    types = Counter((e.dxf.layer, e.dxftype()) for e in ms)
    coords = []
    for e in ms:
        if e.dxftype() == "LWPOLYLINE":
            coords.append((e.dxf.layer, tuple(sorted(
                (round(x, 1), round(y, 1)) for x, y, *_ in e.get_points()))))
    return types, sorted(coords)


class TestOnEntities:

    def test_emet_des_paquets(self):
        paquets = []
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            convert_to_dxf(_raster(d / "p.png"), d / "out",
                           params={"max_samples": 180},
                           on_entities=paquets.append, on_log=lambda *a: None)
        assert paquets                                   # au moins un paquet émis
        calque, points = paquets[0][0]
        assert isinstance(calque, str) and len(points) >= 2   # (calque, liste de points)

    def test_dxf_identique_avec_ou_sans_callback(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            img = _raster(d / "p.png")
            sans = convert_to_dxf(img, d / "sans", params={"max_samples": 180},
                                  on_log=lambda *a: None)
            avec = convert_to_dxf(img, d / "avec", params={"max_samples": 180},
                                  on_entities=lambda _p: None, on_log=lambda *a: None)
            assert _stats(sans) == _stats(avec)          # DXF strictement identique
