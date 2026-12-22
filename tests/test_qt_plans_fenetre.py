"""Retouches 2F R2/R5/R7 — Plans → DXF piloté DEPUIS la fenêtre principale (faux pipeline).

Conforme à la règle « les tests d'écran passent par la fenêtre, en naviguant comme un
utilisateur » : on ajoute un plan dans PagePlans, on clique « Lancer », et on suit le flux
jusqu'à l'écran d'attente, ses boutons de fin et l'arrêt — sans aucun calcul CAD réel.
"""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
ezdxf = pytest.importorskip("ezdxf")

from trios_qt import animations, reglages, theme  # noqa: E402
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
    chemin = dossier / (source.stem + ".dxf")        # écrit un VRAI DXF (dessin minimal)
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    for y in range(120, 181, 5):
        m.add_line((120, y), (260, y))
    doc.saveas(str(chemin))
    return chemin


def _gabarit(tmp_path):
    """Gabarit complet (blocs + présentations + table de folios) pour produire un dossier."""
    doc = ezdxf.new("R2010")
    cadre = doc.blocks.new("CadreA3-h")
    cadre.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    cart = doc.blocks.new("136_cartouche_transpole")
    cart.add_lwpolyline([(0, 0), (180, 0), (180, 40), (0, 40)], close=True)
    for tag, dft in [("FOLIO", ""), ("INDICE", ""), ("TITRE_DOCUMENT", ""),
                     ("REF_FOURNISSEUR", "#"), ("REF_PRINCIPAL", "")]:
        cart.add_attdef(tag, (2, 2), text=dft)
    for nom, vc in (("002", (500, 600)), ("003", (1500, 600))):
        lay = doc.layouts.new(nom)
        lay.add_viewport(center=(210, 150), size=(380, 263), view_center_point=vc,
                         view_height=263 / 0.25)
        lay.add_blockref("136_cartouche_transpole", (330, 10))
    c133 = doc.blocks.new("133_cartouche_transpole")
    c133.add_lwpolyline([(0, 0), (160, 0), (160, 50), (0, 50)], close=True)
    for i, tag in enumerate(["TITRE", "REF_PRINC", "REF_FOUR", "NIV_MAIN", "NOM", "FORMAT",
                             "NBPAGES", "ECHELLE", "ANN_REMPL", "REV", "NOM_VALID", "NOM_DESS"]):
        c133.add_attdef(tag, (2, 2 + i * 3), text="")
    doc.blocks.new("Historique_transpole").add_lwpolyline(
        [(0, 0), (180, 0), (180, 20), (0, 20)], close=True)
    doc.blocks.new("Zone industriel").add_lwpolyline(
        [(0, 0), (60, 0), (60, 40), (0, 40)], close=True)
    lf = doc.blocks.new("Liste_Folio")
    for i, tag in enumerate(["NUMFOLIO", "DESIGNATION", "INDICE"]):
        lf.add_attdef(tag, (2 + i * 20, 0), text="")
    m = doc.modelspace()
    for x in (500, 520, 630, 660):
        m.add_line((x, 400), (x, 480), dxfattribs={"layer": "BYES_TABLEAU"})
    for y in (400, 470, 480):
        m.add_line((500, y), (660, y), dxfattribs={"layer": "BYES_TABLEAU"})
    for tag, x in (("FOLIO", 505), ("DESIGNATION", 522), ("INDICE", 632)):
        m.add_mtext(tag, dxfattribs={"insert": (x, 476), "char_height": 2,
                                     "layer": "BYES_TABLEAU"})
    for y in (468, 464, 460):
        m.add_blockref("Liste_Folio", (502, y), dxfattribs={"xscale": 0.5, "yscale": 0.5})
    pgdg = doc.layouts.new("PGDG")
    pgdg.add_blockref("CadreA3-h", (0, 3))
    pgdg.add_blockref("133_cartouche_transpole", (390, 12))
    pgdg.add_blockref("Zone industriel", (209, 72))
    pgdg.add_blockref("Historique_transpole", (390, 276))
    chemin = tmp_path / "gabarit.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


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
def _app(qtbot, tmp_path):
    reglages.configurer_pour_tests(tmp_path)
    reglages.ecrire_gabarit(_gabarit(tmp_path))     # Lancer produit un dossier (gabarit requis)
    creer_application([])
    theme.appliquer_theme(creer_application([]))
    animations.definir_reduction(True)   # pas de fondu pendant les assertions
    yield
    animations.reinitialiser()
    reglages.configurer_pour_tests(None)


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

    def test_bouton_ouvrir_dxf_emet_le_dossier(self, _app, qtbot, tmp_path):
        f = _fenetre(qtbot, _fabrique_synchrone)
        recu = []
        f.page_attente_plan.ouvrir_dxf.connect(recu.append)
        _lancer_depuis_la_fenetre(f, tmp_path / "P2.pdf")
        qtbot.waitUntil(lambda: f.page_attente_plan.badge.text() == "Terminé", timeout=2000)
        f.page_attente_plan.bouton_ouvrir_dxf.click()
        assert recu == [str(tmp_path / "dossier_plans.dxf")]   # « Ouvrir le DXF » = le dossier

    def test_mini_fenetre_depuis_l_ecran(self, _app, qtbot, tmp_path):
        f = _fenetre(qtbot, _fabrique_synchrone)
        _lancer_depuis_la_fenetre(f, tmp_path / "P3.pdf")
        f.page_attente_plan.bouton_mini.click()               # ne doit pas lever
        assert f.mini.isVisible() is True


class TestDossierParLaFenetre:
    """Lancer produit le dossier complet : vectorisation + assemblage PGDG/folios."""

    def test_lancer_produit_le_dossier(self, _app, qtbot, tmp_path):
        f = _fenetre(qtbot, _fabrique_synchrone)
        f.boutons["plans"].click()
        carte = f.page_plans.carte_dossier
        carte.remplir({
            "titre": "BASSE TENSION TUNNEL",
            "cartouche_133": {"ref": "P1B.C.PRE.ECL.204.037", "revision": "B",
                              "dessinateur": "BTP INGENIERIE"},
            "indice_garde": "B", "indice_sommaire": "B",
            "folios": [{"designation": "IMPLANTATION TUNNEL", "indice": "A"},
                       {"designation": "IMPLANTATION TUNNEL", "indice": "A"}]})
        f.page_plans.liste.addItem(str(tmp_path / "P1.pdf"))
        f.page_plans.liste.addItem(str(tmp_path / "P2.pdf"))
        f.page_plans._maj_etat_vide()
        f.page_plans.bouton_lancer.click()
        qtbot.waitUntil(lambda: f.page_attente_plan.badge.text() == "Terminé", timeout=3000)

        # Retouche : le dossier est nommé d'après la référence principale de la carte.
        attendu = tmp_path / "P1B.C.PRE.ECL.204.037.dxf"
        doc = ezdxf.readfile(str(attendu))
        noms = [la.name for la in doc.layouts]
        assert {"PGDG", "001", "002", "003"} <= set(noms)
        c133 = {a.dxf.tag: a.dxf.text for e in doc.layouts.get("PGDG")
                if e.dxftype() == "INSERT" and e.dxf.name == "133_cartouche_transpole"
                for a in e.attribs}
        assert c133["REF_PRINC"] == "P1B.C.PRE.ECL.204.037"
        assert c133["REV"] == "B" and c133["NBPAGES"] == "4"
        c136 = {a.dxf.tag: a.dxf.text for e in doc.layouts.get("002")
                if e.dxftype() == "INSERT" and e.dxf.name == "136_cartouche_transpole"
                for a in e.attribs}
        assert c136["TITRE_DOCUMENT"] == "BASSE TENSION TUNNEL"
        lf = [e for e in doc.layouts.get("001") if e.dxftype() == "INSERT"
              and e.dxf.name == "Liste_Folio"]
        assert len(lf) == 4                                    # garde + sommaire + 2 plans
        assert reglages.lire_dernier_dossier() == str(attendu)

    def test_ecran_fin_affiche_le_resume_dossier(self, _app, qtbot, tmp_path):
        # Finition 2c-bis : à la fin, « Dossier écrit : dossier_plans.dxf · N folios ».
        f = _fenetre(qtbot, _fabrique_synchrone)
        _lancer_depuis_la_fenetre(f, tmp_path / "P9.pdf")
        qtbot.waitUntil(lambda: f.page_attente_plan.badge.text() == "Terminé", timeout=3000)
        resume = f.page_attente_plan.resume_fin
        assert resume.isHidden() is False
        assert resume.text() == "Dossier écrit : dossier_plans.dxf · 2 folios"   # 001 + 002

    def test_preremplissage_au_demarrage(self, _app, qtbot, tmp_path):
        from cad import dossier_plans as dp
        pdoc = ezdxf.new("R2010")
        mm = pdoc.modelspace()
        for y in range(120, 181, 5):
            mm.add_line((120, y), (260, y))
        plan = tmp_path / "p.dxf"
        pdoc.saveas(str(plan))
        sortie = tmp_path / "ancien_dossier.dxf"
        dp.assembler_dossier([str(plan)], reglages.lire_gabarit(),
                             {"titre": "ANCIEN TITRE", "cartouche_133": {"ref": "REF-X"},
                              "indice_garde": "B",
                              "folios": [{"designation": "TUNNEL", "indice": "A"}]},
                             str(sortie), pages_garde=True)
        reglages.ecrire_dernier_dossier(str(sortie))
        from trios_qt.page_plans import PagePlans
        page = PagePlans()
        qtbot.addWidget(page)
        champs = page.carte_dossier.champs()
        assert champs["titre"] == "ANCIEN TITRE"
        assert champs["cartouche_133"]["ref"] == "REF-X"

    def test_sans_gabarit_avertit_sans_bloquer(self, _app, qtbot, tmp_path):
        # Sans gabarit : avertissement NON modal (ne fige jamais le fil d'interface, donc ni les
        # tests ni l'appli) et aucun lancement. Pas de monkeypatch sur le dialogue → si l'appel
        # était modal/bloquant, ce test gèlerait ; son passage prouve le durcissement.
        reglages.ecrire_gabarit("")                            # aucun gabarit choisi
        f = _fenetre(qtbot, _fabrique_synchrone)
        _lancer_depuis_la_fenetre(f, tmp_path / "P.pdf")       # ne doit jamais bloquer
        assert f._dernier_avertissement is not None            # message affiché
        assert "Gabarit" in f._dernier_avertissement[0]        # titre « Gabarit manquant »
        assert f.ecran_courant() != "attente_plan"             # pas de lancement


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
