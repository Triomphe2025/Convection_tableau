"""Retouches 2F R2/R5/R7 — Plans → DXF piloté DEPUIS la fenêtre principale (faux pipeline).

Conforme à la règle « les tests d'écran passent par la fenêtre, en naviguant comme un
utilisateur » : on ajoute un plan dans PagePlans, on clique « Lancer », et on suit le flux
jusqu'à l'écran d'attente, ses boutons de fin et l'arrêt — sans aucun calcul CAD réel.
"""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from trios_qt import animations, theme  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import FenetrePrincipale  # noqa: E402
from trios_qt.service_plans import ServicePlans  # noqa: E402


def _faux_pipeline(source, dossier, params, on_step_start, on_step_done, on_entities, on_log,
                   on_apercu=None):
    on_step_start("separation")
    on_step_done("separation", {})
    on_step_start("vectorisation")
    on_entities([("GEOMETRIE", [(0.0, 0.0), (10.0, 10.0)])])
    on_step_done("vectorisation", {"geom": 1})
    on_step_start("export")
    on_step_done("export", {"total": 1})
    return dossier / (source.stem + ".dxf")


def _fabrique_synchrone(travaux, params, on_evenement):
    # Vrai ServicePlans + faux pipeline, exécuté de façon synchrone (demarrer == executer) pour un
    # test déterministe ; repère neutre (fichiers fabriqués inexistants).
    svc = ServicePlans(travaux, params, convertir_fn=_faux_pipeline,
                       on_evenement=on_evenement, repere_fn=lambda s: {})
    svc.demarrer = svc.executer
    return svc


class _ServiceEspion:
    """Faux service non lancé (plan « en cours ») : sert à tester l'arrêt (R5)."""

    def __init__(self, *a, **k):
        self.arrete = False

    def demarrer(self):
        pass                      # ne fait rien : la série reste « en cours »

    def arreter(self):
        self.arrete = True


@pytest.fixture
def _app(qtbot):
    creer_application([])
    theme.appliquer_theme(creer_application([]))
    animations.definir_reduction(True)   # pas de fondu pendant les assertions
    yield
    animations.reinitialiser()


def _fenetre(qtbot, fabrique):
    f = FenetrePrincipale(fabrique_service_plans=fabrique)
    qtbot.addWidget(f)
    return f


def _lancer_depuis_la_fenetre(f, plan):
    f.boutons["plans"].click()                       # écran Plans par la barre latérale
    f.page_plans.liste.addItem(str(plan))
    f.page_plans._maj_etat_vide()
    f.page_plans.bouton_lancer.click()               # clic utilisateur « Lancer la vectorisation »


class TestFluxParLaFenetre:

    def test_lancer_relaie_les_evenements_et_affiche_la_fin(self, _app, qtbot, tmp_path):
        f = _fenetre(qtbot, _fabrique_synchrone)
        _lancer_depuis_la_fenetre(f, tmp_path / "P1.pdf")
        assert f.ecran_courant() == "attente_plan"
        # Les événements du faux pipeline traversent le même pont Qt (QueuedConnection) : on pompe.
        qtbot.waitUntil(lambda: f.page_attente_plan.badge.text() == "Terminé", timeout=2000)
        page = f.page_attente_plan
        assert page.etapes["Export DXF"].property("etat") == "fait"
        assert "DXF écrit" in page.cartes_serie["P1.pdf"][1].text()
        # isHidden() = drapeau local (la fenêtre n'est pas montrée hors écran → isVisible() faux).
        assert page.bouton_ouvrir_dxf.isHidden() is False      # bouton de fin révélé
        assert page.bouton_ouvrir_dossier.isHidden() is False

    def test_bouton_ouvrir_dxf_emet_le_chemin(self, _app, qtbot, tmp_path):
        f = _fenetre(qtbot, _fabrique_synchrone)
        recu = []
        f.page_attente_plan.ouvrir_dxf.connect(recu.append)
        _lancer_depuis_la_fenetre(f, tmp_path / "P2.pdf")
        qtbot.waitUntil(lambda: f.page_attente_plan.badge.text() == "Terminé", timeout=2000)
        f.page_attente_plan.bouton_ouvrir_dxf.click()
        assert recu == [str(tmp_path / "P2.dxf")]              # chemin du DXF produit

    def test_mini_fenetre_depuis_l_ecran(self, _app, qtbot, tmp_path):
        f = _fenetre(qtbot, _fabrique_synchrone)
        _lancer_depuis_la_fenetre(f, tmp_path / "P3.pdf")
        f.page_attente_plan.bouton_mini.click()               # ne doit pas lever
        assert f.mini.isVisible() is True


class TestArretParLaFenetre:

    def test_arreter_annonce_la_fin_du_plan_en_cours(self, _app, qtbot, tmp_path):
        espion = _ServiceEspion()
        f = _fenetre(qtbot, lambda t, p, e: espion)
        _lancer_depuis_la_fenetre(f, tmp_path / "P4.pdf")
        page = f.page_attente_plan
        page.bouton_arreter.click()
        assert espion.arrete is True                           # le service a reçu l'arrêt
        assert page.badge.text() == "Arrêt demandé…"
        assert page.bouton_arreter.text() == "Arrêt après ce plan"
        assert page.bouton_arreter.isEnabled() is False        # plus de double clic possible


class TestEtatVideEtDepot:

    def test_etat_vide_puis_liste(self, _app, qtbot):
        f = _fenetre(qtbot, _fabrique_synchrone)
        f.boutons["plans"].click()
        page = f.page_plans
        assert page.zone_depot.isHidden() is False             # liste vide → zone de dépôt
        assert page.liste.isHidden() is True
        page.ajouter_fichiers([Path("plan.tif")])
        assert page.zone_depot.isHidden() is True              # un plan ajouté → la liste
        assert page.liste.isHidden() is False
        assert page.liste.count() == 1

    def test_depot_ajoute_les_formats_acceptes(self, _app, qtbot):
        f = _fenetre(qtbot, _fabrique_synchrone)
        f.boutons["plans"].click()
        page = f.page_plans
        page.ajouter_fichiers(["a.tif", "note.txt", "b.pdf", "c.dwg"])
        textes = [page.liste.item(i).text() for i in range(page.liste.count())]
        assert textes == ["a.tif", "b.pdf"]                    # .txt et .dwg refusés
