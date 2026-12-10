"""Retouches 2F-bis B6 — pastilles d'en-tête, badge « DXF écrit » sur la vue, icône de série.

Petites touches d'habillage de l'écran d'attente (le surcoût du suivi en direct est négligeable).
Vérifiées par la présence et l'état des widgets ; l'aspect final est contrôlé par capture.
"""
import pytest

pytest.importorskip("PySide6")

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_attente_plan import PageAttentePlan  # noqa: E402


@pytest.fixture
def page(qtbot):
    creer_application([])
    p = PageAttentePlan()
    qtbot.addWidget(p)
    return p


class TestPastilles:

    def test_trois_pastilles_d_entete(self, page):
        textes = [p.text() for p in page.pastilles_info]
        assert "Plan scanné · vectorisation" in textes
        assert "Sur ce PC · gratuit" in textes
        assert "→ DXF AutoCAD" in textes


class TestBadgeDxf:

    def test_badge_cache_au_depart_visible_a_la_fin(self, page):
        assert page.badge_dxf.isHidden() is True
        page.sur_evenement({"type": "plan_fini", "nom": "a.tif", "dxf": "a.dxf", "compteurs": {}})
        page.sur_evenement({"type": "fini"})
        assert page.badge_dxf.isHidden() is False        # « DXF écrit » révélé à la fin

    def test_badge_reste_cache_si_arrete(self, page):
        page.sur_evenement({"type": "arrete"})
        assert page.badge_dxf.isHidden() is True          # arrêt : pas de « DXF écrit »


class TestIconeSerie:

    def test_carte_de_serie_a_une_icone(self, page):
        page.definir_serie(["plan1.tif"])
        carte, _ = page.cartes_serie["plan1.tif"]
        from PySide6.QtWidgets import QLabel
        icones = [w for w in carte.findChildren(QLabel)
                  if w.objectName() == "icone_plan" and w.text().strip()]
        assert icones, "la carte de série ne porte pas d'icône"
