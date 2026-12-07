"""Retouche 2E point 4 — garde-fou contre les zones blanches (le problème revient : barre latérale
en 2A, listes ici). Ouvre chaque écran de la fenêtre, parcourt les widgets visibles (champs, listes
déroulantes, listes, zones défilantes) et échoue si l'un a un fond clair alors que le thème est
sombre. Vérifié par capture (grab). Aucune donnée client.
"""
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractScrollArea, QApplication, QComboBox, QLineEdit, QWidget,
)

from trios_qt import animations, reglages, theme  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import FenetrePrincipale  # noqa: E402

# Champs, listes déroulantes, listes et zones défilantes (QListWidget / QPlainTextEdit en sont).
_CLASSES = (QLineEdit, QComboBox, QAbstractScrollArea)
_LUM_CLAIR = 0.8     # luminance d'un pixel « très clair »
_PART_MAX = 0.02     # part maximale de pixels très clairs tolérée (une moyenne cachait le blanc)


def _part_pixels_clairs(widget) -> float:
    """Part des pixels très clairs d'un widget (compte les pixels, pas une moyenne : une liste
    sombre tachée de blanc garde une moyenne basse mais trahit des bords clairs)."""
    image = widget.grab().toImage()
    if image.width() == 0 or image.height() == 0:
        return 0.0
    # Échantillon fin SANS lissage (le lissage fond les bords blancs dans le gris et les cache).
    cote = 48
    petit = image.scaled(cote, cote, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.FastTransformation)
    clairs, n = 0, 0
    for y in range(petit.height()):
        for x in range(petit.width()):
            c = petit.pixelColor(x, y)
            lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
            if lum > _LUM_CLAIR:
                clairs += 1
            n += 1
    return clairs / max(n, 1)


def test_aucun_fond_clair_en_theme_sombre(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr("config.Config.MODELES_UTILISATEUR", tmp_path / "t.json", raising=False)
    reglages.configurer_pour_tests(tmp_path)
    app = creer_application([])
    theme.appliquer_theme(app)
    animations.definir_reduction(True)
    f = FenetrePrincipale(points_a_relire=3)
    qtbot.addWidget(f)
    f.setFixedSize(1360, 880)
    f.show()
    qtbot.waitExposed(f)
    coupables = []
    for cle, page in list(f.pages.items()):
        f.aller_a(cle)
        QApplication.processEvents()
        QApplication.processEvents()
        for w in page.findChildren(QWidget):
            if not isinstance(w, _CLASSES):
                continue
            if not w.isVisible() or w.width() < 4 or w.height() < 4:
                continue
            part = _part_pixels_clairs(w)
            if part > _PART_MAX:
                coupables.append((cle, type(w).__name__, w.objectName(), round(part, 3)))
    animations.reinitialiser()
    assert not coupables, f"fonds clairs en thème sombre : {coupables}"
