"""Phase 2F F3b — écran d'attente « Vectorisation en direct » piloté par les événements.

Les étapes avancent, les compteurs par calque s'accumulent, la série se met à jour ; et un FAUX
pipeline branché sur l'écran (via ServicePlans) le remplit de bout en bout, sans calcul réel.
Données fabriquées.
"""
import pytest

pytest.importorskip("PySide6")

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_attente_plan import PageAttentePlan  # noqa: E402
from trios_qt.service_plans import ServicePlans  # noqa: E402


@pytest.fixture
def page(qtbot):
    creer_application([])

    def _fabrique():
        p = PageAttentePlan()
        qtbot.addWidget(p)
        return p
    return _fabrique


class TestEvenements:

    def test_plan_debut_pose_le_titre_et_la_serie(self, page):
        p = page()
        p.definir_serie(["a.pdf", "b.pdf"])
        p.sur_evenement({"type": "plan_debut", "nom": "a.pdf", "index": 0, "total": 2})
        assert p.titre.text() == "a.pdf"
        assert p.cartes_serie["a.pdf"][1].text() == "en cours"

    def test_etape_active_puis_faite(self, page):
        p = page()
        p.sur_evenement({"type": "etape", "nom": "Vecteurs"})
        assert p.etape_active == "Vecteurs"
        assert p.etapes["Vecteurs"].property("etat") == "active"
        p.sur_evenement({"type": "etape_finie", "nom": "Vecteurs", "compteurs": {}})
        assert p.etapes["Vecteurs"].property("etat") == "fait"

    def test_compteurs_par_calque_cumules(self, page):
        p = page()
        p.sur_evenement({"type": "entites", "paquet": [("GEOMETRIE", [(0, 0)]),
                                                       ("TEXTE", [(1, 1)])]})
        p.sur_evenement({"type": "entites", "paquet": [("GEOMETRIE", [(2, 2)])]})
        assert p.compteurs_calque == {"GEOMETRIE": 2, "TEXTE": 1}
        assert p.total_entites.text() == "3 entités"

    def test_compte_rattache_au_plan_affiche(self, page):
        # Retouche : le compte est celui du plan affiché, pas de la série (« Plan 002 · … »).
        p = page()
        p.definir_serie(["P1B-C-204-037-002.tif"])
        p.sur_evenement({"type": "plan_debut", "nom": "P1B-C-204-037-002.tif",
                         "index": 0, "total": 1})
        p.sur_evenement({"type": "entites", "paquet": [("GEOMETRIE", [(0, 0)]),
                                                       ("GEOMETRIE", [(1, 1)])]})
        assert p.total_entites.text() == "Plan 002 · 2 entités"

    def test_plan_fini_marque_la_serie(self, page):
        p = page()
        p.definir_serie(["a.pdf"])
        p.sur_evenement({"type": "plan_fini", "nom": "a.pdf", "dxf": "a.dxf", "compteurs": {}})
        assert "DXF écrit" in p.cartes_serie["a.pdf"][1].text()


class TestSignaux:

    def test_arreter_emet(self, page, qtbot):
        p = page()
        recus = []
        p.arret_demande.connect(lambda: recus.append(True))
        p.bouton_arreter.click()
        assert recus == [True]


class TestTraceEtOverlay:

    def test_entites_tracent_des_lignes(self, page):
        p = page()
        p.sur_evenement({"type": "entites",
                         "paquet": [("GEOMETRIE", [(0, 0), (10, 10), (20, 0)])]})
        assert len(p._items_vecteurs) == 1       # un tracé dessiné dans la scène

    def test_plan_debut_vide_la_scene(self, page):
        p = page()
        p.sur_evenement({"type": "entites", "paquet": [("GEOMETRIE", [(0, 0), (5, 5)])]})
        p.sur_evenement({"type": "plan_debut", "nom": "x.pdf", "index": 0, "total": 1})
        assert p._items_vecteurs == []           # la scène repart vide

    def test_curseur_regle_l_opacite_du_scan(self, page, tmp_path):
        from PySide6.QtGui import QImage
        img = tmp_path / "scan.png"
        QImage(20, 20, QImage.Format.Format_RGB32).save(str(img))
        p = page()
        p.definir_scan(img)
        p.curseur_opacite.setValue(80)
        assert abs(p._scan_item.opacity() - 0.8) < 0.01


class TestResumeFin:
    """Écran de fin : « Dossier écrit : <nom>.dxf · N folios » (finition 2c-bis)."""

    def test_dossier_fini_puis_fini_affiche_le_resume(self, page):
        p = page()
        p.sur_evenement({"type": "dossier_fini", "dxf": "/x/dossier_plans.dxf", "folios": 3})
        p.sur_evenement({"type": "fini"})
        assert p.resume_fin.isHidden() is False
        assert p.resume_fin.text() == "Dossier écrit : dossier_plans.dxf · 3 folios"

    def test_arrete_n_affiche_pas_le_resume(self, page):
        p = page()
        p.sur_evenement({"type": "dossier_fini", "dxf": "/x/d.dxf", "folios": 2})
        p.sur_evenement({"type": "arrete"})
        assert p.resume_fin.isHidden() is True


class TestFauxPipelineVersEcran:
    """Le FAUX pipeline (via ServicePlans) remplit l'écran : étapes, compteurs, série."""

    def test_de_bout_en_bout(self, page, tmp_path):
        p = page()
        p.definir_serie(["a.pdf"])

        def faux(source, dossier, params, on_step_start, on_step_done, on_entities, on_log,
                 on_apercu=None):
            on_step_start("separation")
            on_step_done("separation", {})
            on_step_start("vectorisation")
            on_entities([("GEOMETRIE", [(0, 0), (1, 1)]), ("TEXTE", [(2, 2)])])
            on_step_done("vectorisation", {"geom": 1, "texte": 1})
            on_step_start("export")
            on_step_done("export", {"total": 2})
            return dossier / "a.dxf"

        svc = ServicePlans([(tmp_path / "a.pdf", tmp_path)], {}, convertir_fn=faux,
                           on_evenement=p.sur_evenement)
        svc.executer()
        assert p.etapes["Vecteurs"].property("etat") == "fait"
        assert p.etapes["Export DXF"].property("etat") == "fait"
        assert p.compteurs_calque == {"GEOMETRIE": 1, "TEXTE": 1}
        assert "DXF écrit" in p.cartes_serie["a.pdf"][1].text()
