"""Retouches 2F-bis B3 — scan affiché en négatif (traits clairs sur fond sombre, comme 08_a).

Le fond d'un plan est du papier blanc : affiché tel quel, il éblouit et noie le tracé rose. On
l'inverse (le blanc devient sombre, les traits deviennent clairs). Le curseur d'opacité est
inchangé. Données fabriquées.
"""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QColor, QImage  # noqa: E402

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_attente_plan import PageAttentePlan  # noqa: E402


@pytest.fixture
def page(qtbot):
    creer_application([])
    p = PageAttentePlan()
    qtbot.addWidget(p)
    return p


def _scan_blanc(tmp_path):
    chemin = tmp_path / "blanc.png"
    img = QImage(16, 16, QImage.Format.Format_RGB32)
    img.fill(QColor(255, 255, 255))      # papier blanc
    img.save(str(chemin))
    return chemin


class TestScanNegatif:

    def test_scan_blanc_affiche_sombre(self, page, tmp_path):
        page.definir_scan(_scan_blanc(tmp_path))
        couleur = page._scan_item.pixmap().toImage().pixelColor(8, 8)
        assert couleur.red() < 40 and couleur.green() < 40 and couleur.blue() < 40, \
            f"le blanc n'a pas été inversé : {couleur.getRgb()}"

    def test_opacite_toujours_reglable(self, page, tmp_path):
        page.definir_scan(_scan_blanc(tmp_path))
        page.curseur_opacite.setValue(70)
        assert abs(page._scan_item.opacity() - 0.70) < 0.01   # curseur inchangé
