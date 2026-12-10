"""Retouches 2F-bis B2 — couches d'aperçu superposées au scan + chronomètre par étape.

ServicePlans transforme on_apercu(etape, masque) en événement « apercu » (PNG teinté) ; l'écran
superpose chaque couche au scan et affiche la durée de chaque étape. Faux pipeline, sans CAD réel.
"""
import pytest

pytest.importorskip("PySide6")
np = pytest.importorskip("numpy")

from PySide6.QtGui import QImage  # noqa: E402

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_attente_plan import PageAttentePlan  # noqa: E402
from trios_qt.service_plans import ServicePlans  # noqa: E402


@pytest.fixture
def page(qtbot):
    creer_application([])
    p = PageAttentePlan()
    qtbot.addWidget(p)
    return p


class TestServiceEmetApercu:

    def test_on_apercu_devient_un_evenement_image(self, tmp_path):
        def faux(source, dossier, params, on_step_start, on_step_done, on_entities, on_log,
                 on_apercu=None):
            masque = np.zeros((12, 20), dtype=np.uint8)
            masque[4:8, 5:15] = 255                     # zone de texte fictive
            on_apercu("separation", masque)
            return dossier / (source.stem + ".dxf")

        events = []
        svc = ServicePlans([(tmp_path / "a.tif", tmp_path)], {}, convertir_fn=faux,
                           on_evenement=events.append, repere_fn=lambda s: {})
        svc.executer()
        apercus = [e for e in events if e["type"] == "apercu"]
        assert len(apercus) == 1
        assert apercus[0]["etape"] == "Textes et traits"       # nom affiché de « separation »
        from pathlib import Path
        assert Path(apercus[0]["image"]).exists()               # PNG teinté écrit


class TestEcranApercus:

    def _scan(self, tmp_path):
        c = tmp_path / "scan.png"
        QImage(40, 30, QImage.Format.Format_RGB32).save(str(c))
        return c

    def test_apercu_ajoute_une_couche(self, page, tmp_path):
        c = tmp_path / "couche.png"
        QImage(40, 30, QImage.Format.Format_ARGB32).save(str(c))
        scan = str(self._scan(tmp_path))
        page.sur_evenement({"type": "plan_debut", "nom": "p.tif", "scan": scan,
                            "scale": 1.0, "scan_w_px": 40, "scan_h_px": 30, "y_vers_haut": False})
        page.sur_evenement({"type": "apercu", "etape": "Squelette", "image": str(c)})
        assert len(page._apercus) == 1

    def test_plan_debut_efface_les_couches(self, page, tmp_path):
        c = tmp_path / "couche.png"
        QImage(10, 10, QImage.Format.Format_ARGB32).save(str(c))
        page.sur_evenement({"type": "apercu", "etape": "Squelette", "image": str(c)})
        page.sur_evenement({"type": "plan_debut", "nom": "x.tif", "index": 0, "total": 1})
        assert page._apercus == []


class TestChrono:

    def test_duree_par_etape(self, page, monkeypatch):
        # Horloge contrôlée : « Squelette » dure 5 s.
        from trios_qt import page_attente_plan as mod
        horloge = {"t": 100.0}
        monkeypatch.setattr(mod.time, "monotonic", lambda: horloge["t"])
        page.sur_evenement({"type": "etape", "nom": "Squelette"})
        horloge["t"] = 105.0
        page.sur_evenement({"type": "etape_finie", "nom": "Squelette", "compteurs": {}})
        assert abs(page._chrono["Squelette"] - 5.0) < 0.01
        assert "·" in page.etapes["Squelette"].text()           # durée affichée sur l'étape
        assert "0:05" in page.etapes["Squelette"].text()
