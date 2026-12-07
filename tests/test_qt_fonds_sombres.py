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
_SEUIL_CLAIR = 0.6   # luminance moyenne au-dessus de laquelle le fond est « clair »


def _luminance_moyenne(widget) -> float:
    image = widget.grab().toImage()
    if image.width() == 0 or image.height() == 0:
        return 0.0
    petit = image.scaled(8, 8, Qt.AspectRatioMode.IgnoreAspectRatio,
                         Qt.TransformationMode.SmoothTransformation)
    total, n = 0.0, 0
    for y in range(petit.height()):
        for x in range(petit.width()):
            c = petit.pixelColor(x, y)
            total += 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
            n += 1
    return total / max(n, 1)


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
            lum = _luminance_moyenne(w)
            if lum > _SEUIL_CLAIR:
                coupables.append((cle, type(w).__name__, w.objectName(), round(lum, 2)))
    animations.reinitialiser()
    assert not coupables, f"fonds clairs en thème sombre : {coupables}"
