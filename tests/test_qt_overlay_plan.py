"""Retouches 2F R3/R4 — superposition tracé / scan alignée, avec le VRAI pipeline.

Les entités du pipeline arrivent en mm (= pixels × scale) ; l'écran les ramène au repère pixel du
scan (÷ scale, sans inverser y pour le pipeline actuel). On le prouve en vectorisant un petit TIF
fabriqué où un dessin simple est placé DANS UN COIN (une inversion de y ou un facteur d'échelle
oublié déplacerait le tracé loin) : le rectangle englobant du tracé doit recouvrir celui du dessin
sur le scan, à quelques pixels près. On ne suppose pas le sens de y : c'est la mesure qui tranche.
"""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("scipy")
from PIL import Image, ImageDraw  # noqa: E402

from cad import convert_to_dxf, repere_scan  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_attente_plan import PageAttentePlan  # noqa: E402


# Dessin franchement dans le COIN HAUT-GAUCHE (traits intérieurs, loin des bords → pas le CADRE) :
# s'il était retourné en y, il basculerait dans le bas de l'image (écart ~120 px), donc visible.
DESSIN = {
    "ligne_h": ((30, 30), (170, 30)),
    "ligne_diag": ((30, 55), (150, 150)),
}
CERCLE_CENTRE = (210, 80)
CERCLE_RAYON = 40
# Rectangle englobant attendu du dessin, en pixels du scan (xmin, ymin, xmax, ymax).
BBOX_DESSIN = (30, 30, CERCLE_CENTRE[0] + CERCLE_RAYON, 150)


def _fabriquer_tif(chemin: Path, dpi: int) -> None:
    img = Image.new("L", (420, 280), 255)
    d = ImageDraw.Draw(img)
    for (a, b) in DESSIN.values():
        d.line([a, b], fill=0, width=3)
    cx, cy = CERCLE_CENTRE
    d.ellipse([cx - CERCLE_RAYON, cy - CERCLE_RAYON, cx + CERCLE_RAYON, cy + CERCLE_RAYON],
              outline=0, width=3)
    img.save(str(chemin), dpi=(dpi, dpi))


def _bbox_items(page) -> tuple:
    # Rectangle englobant des SEULS tracés (pas le pixmap du scan), en coordonnées de scène (px).
    rects = [it.sceneBoundingRect() for it in page._items_vecteurs]
    assert rects, "aucun tracé produit"
    xmin = min(r.left() for r in rects)
    ymin = min(r.top() for r in rects)
    xmax = max(r.right() for r in rects)
    ymax = max(r.bottom() for r in rects)
    return xmin, ymin, xmax, ymax


def _tracer_depuis_le_pipeline(page, tif: Path, tmp_path: Path) -> tuple:
    paquets = []
    convert_to_dxf(tif, tmp_path, on_entities=paquets.append, on_log=lambda *a, **k: None)
    rep = repere_scan(tif)
    page.sur_evenement({"type": "plan_debut", "nom": tif.name,
                        "scan": rep["image_path"], "scale": rep["scale"],
                        "scan_w_px": rep["w_px"], "scan_h_px": rep["h_px"],
                        "y_vers_haut": rep["y_vers_haut"]})
    for paquet in paquets:
        page.sur_evenement({"type": "entites", "paquet": paquet})
    return _bbox_items(page), rep


@pytest.fixture
def page(qtbot):
    creer_application([])
    p = PageAttentePlan()
    qtbot.addWidget(p)
    return p


class TestSuperpositionAlignee:
    """R3 porte sur l'ALIGNEMENT (pas la complétude) : le tracé doit se poser sur le dessin, dans
    le coin haut-gauche, à la taille du scan — quel que soit le DPI (donc le scale)."""

    @pytest.mark.parametrize("dpi", [100, 300])
    def test_trace_aligne_sur_le_coin_du_dessin(self, page, tmp_path, dpi):
        tif = tmp_path / f"plan_{dpi}.tif"
        _fabriquer_tif(tif, dpi)
        (xmin, ymin, xmax, ymax), rep = _tracer_depuis_le_pipeline(page, tif, tmp_path)
        w, h = rep["w_px"], rep["h_px"]
        # Le scan affiché garde la taille native du TIF (le pipeline traite en pleine résolution).
        assert (w, h) == (420, 280)
        # Origine au coin haut-gauche : le dessin commence à (30, 30).
        assert xmin < 45 and ymin < 45, f"origine décalée {(xmin, ymin)} (dpi={dpi})"
        # Pas de flip : le dessin est en haut ; retourné, il basculerait dans la moitié basse.
        assert ymax < 0.6 * h, f"tracé dans le bas → y inversé {ymax} (dpi={dpi})"
        # Échelle correcte (÷ scale non oublié) : le tracé a sa vraie étendue en pixels.
        etendue = (xmax - xmin, ymax - ymin)
        assert etendue[0] >= 80 and etendue[1] >= 50, f"tracé rétréci {etendue} (dpi={dpi})"
        # Ne déborde pas à droite au-delà du dessin (+ dépassement de spline toléré).
        assert xmax <= BBOX_DESSIN[2] + 28, f"tracé trop large {xmax} (dpi={dpi})"

    def test_sans_division_par_scale_le_trace_s_effondre(self, page, tmp_path):
        # Mutation : repère scale=1 (comme si on oubliait de diviser) → à 300 DPI le tracé rétrécit
        # d'un facteur scale (~0.085) : son étendue tombe sous 80 px. Prouve que ÷ scale est utile.
        tif = tmp_path / "plan_mut.tif"
        _fabriquer_tif(tif, 300)
        paquets = []
        convert_to_dxf(tif, tmp_path, on_entities=paquets.append, on_log=lambda *a, **k: None)
        page.sur_evenement({"type": "plan_debut", "nom": tif.name, "scale": 1.0,
                            "scan_w_px": 420, "scan_h_px": 280, "y_vers_haut": False})
        for paquet in paquets:
            page.sur_evenement({"type": "entites", "paquet": paquet})
        xmin, ymin, xmax, ymax = _bbox_items(page)
        assert (xmax - xmin) < 80, f"attendu effondré, obtenu {(xmax - xmin)}"
