"""Phase 2F F3a — niveaux de finesse Plans → DXF et non-régression DXF.

Chaque niveau donne exactement les mêmes valeurs internes que les réglages manuels ; « standard »
= les défauts de Config. Pour les mêmes réglages, le DXF est identique (entités par calque et par
type, coordonnées arrondies). Raster minuscule fabriqué, dossiers isolés.
"""
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from config import Config
from trios_qt import plans


class TestFinesseParams:

    def test_standard_egale_les_defauts_manuels(self):
        p = plans.finesse_params("standard")
        assert p["max_samples"] == Config.CAD_MAX_SAMPLES     # « nombre de points » manuel
        assert p["text_thresh_px"] == Config.CAD_TEXT_THRESH_PX   # « seuil texte » manuel

    def test_niveaux_ordonnes(self):
        r = plans.finesse_params("rapide")["max_samples"]
        s = plans.finesse_params("standard")["max_samples"]
        pr = plans.finesse_params("precis")["max_samples"]
        assert r < s < pr

    def test_niveau_inconnu_retombe_sur_standard(self):
        assert plans.finesse_params("xxx") == plans.finesse_params("standard")

    def test_params_sont_une_copie(self):
        plans.finesse_params("standard")["max_samples"] = 1
        assert plans.finesse_params("standard")["max_samples"] == Config.CAD_MAX_SAMPLES


class TestEtapesAffichees:

    def test_regroupement_7_vers_5(self):
        assert plans.etape_affichee("chargement") == "Nettoyage"
        assert plans.etape_affichee("pretraitement") == "Nettoyage"
        assert plans.etape_affichee("separation") == "Textes et traits"
        assert plans.etape_affichee("squelettisation") == "Squelette"
        assert plans.etape_affichee("graphe") == "Vecteurs"
        assert plans.etape_affichee("vectorisation") == "Vecteurs"
        assert plans.etape_affichee("export") == "Export DXF"


def _raster(chemin):
    arr = np.ones((80, 100), dtype=np.uint8) * 255
    arr[20:60, 30] = 0
    arr[20:60, 70] = 0
    arr[20, 30:70] = 0
    arr[60, 30:70] = 0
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


class TestDxfIdentiquePourMemesReglages:

    def test_finesse_standard_egale_reglages_manuels(self):
        from cad import convert_to_dxf
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            img = _raster(d / "plan.png")
            a = convert_to_dxf(img, d / "a", params=plans.finesse_params("standard"),
                               on_log=lambda *x: None)
            b = convert_to_dxf(img, d / "b",
                               params={"max_samples": Config.CAD_MAX_SAMPLES,
                                       "text_thresh_px": Config.CAD_TEXT_THRESH_PX},
                               on_log=lambda *x: None)
            assert _stats(a) == _stats(b)      # mêmes entités/calque/type + coordonnées arrondies
