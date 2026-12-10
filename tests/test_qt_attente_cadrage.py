"""Retouches 2F-bis B1 — cadrage de la vue sur le scan dès qu'il est posé.

Avant, fitInView n'était appelé que dans _entites : pendant les ~13 min avant l'étape Vecteurs, la
vue montrait un bout agrandi du scan (barres de défilement). Ici on vérifie que, dès plan_debut,
tout le scan tient dans la vue, et que les barres de défilement sont masquées.
"""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_attente_plan import PageAttentePlan  # noqa: E402


@pytest.fixture
def page(qtbot):
    creer_application([])
    p = PageAttentePlan()
    qtbot.addWidget(p)
    p.resize(800, 600)
    p.show()                       # offscreen : donne une taille réelle aux widgets
    return p


def _scan(tmp_path, w, h):
    chemin = tmp_path / f"scan_{w}x{h}.png"
    QImage(w, h, QImage.Format.Format_RGB32).save(str(chemin))
    return chemin


def _poser_scan(page, chemin, w, h):
    page.sur_evenement({"type": "plan_debut", "nom": "p.tif", "scan": str(chemin),
                        "scale": 1.0, "scan_w_px": w, "scan_h_px": h, "y_vers_haut": False})


def _ratio_remplissage(page):
    # Part du scan (projeté à l'écran) dans la zone visible de la vue : ~1 si cadré, >1 si débordé.
    vp = page.vue.viewport().rect()
    mappe = page.vue.mapFromScene(page._scan_item.sceneBoundingRect()).boundingRect()
    return max(mappe.width() / vp.width(), mappe.height() / vp.height())


class TestCadrage:

    def test_scan_entier_visible_apres_plan_debut(self, page, qtbot, tmp_path):
        c = _scan(tmp_path, 1200, 1800)        # scan bien plus grand que la vue
        _poser_scan(page, c, 1200, 1800)
        qtbot.wait(10)
        r = _ratio_remplissage(page)
        assert r <= 1.05, f"le scan déborde de la vue (ratio {r:.2f})"     # tient dans la vue
        assert r >= 0.80, f"le scan n'occupe pas la vue (ratio {r:.2f})"   # cadré, pas un bout

    def test_barres_de_defilement_masquees(self, page):
        assert page.vue.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        assert page.vue.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff

    def test_recadrage_au_redimensionnement(self, page, qtbot, tmp_path):
        c = _scan(tmp_path, 1200, 1800)
        _poser_scan(page, c, 1200, 1800)
        qtbot.wait(10)
        page.resize(500, 900)                  # l'utilisateur agrandit/réduit la fenêtre
        qtbot.wait(10)
        r = _ratio_remplissage(page)
        assert r <= 1.05, f"scan débordé après redimensionnement (ratio {r:.2f})"
