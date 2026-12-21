"""Étape 3 — fenêtre principale : chaque bouton de la barre latérale affiche sa page."""
import pytest

pytest.importorskip("PySide6")

from trios_qt import animations, theme  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.fenetre import NAV_BAS, NAV_PRINCIPALE, FenetrePrincipale  # noqa: E402

TOUTES_LES_CLES = [c for c, _, _ in NAV_PRINCIPALE] + [c for c, _, _ in NAV_BAS]


@pytest.fixture
def fenetre(qtbot):
    creer_application([])
    theme.appliquer_theme(creer_application([]))
    # Navigation déterministe : pas de fondu en cours pendant les assertions.
    animations.definir_reduction(True)
    f = FenetrePrincipale(points_a_relire=12)
    qtbot.addWidget(f)
    yield f
    animations.reinitialiser()


def test_ecran_par_defaut_est_convertir(fenetre):
    assert fenetre.ecran_courant() == "convertir"
    assert fenetre.boutons["convertir"].isChecked()


def test_chaque_bouton_affiche_sa_page(fenetre):
    for cle in TOUTES_LES_CLES:
        fenetre.boutons[cle].click()
        assert fenetre.ecran_courant() == cle, f"le bouton {cle} n'a pas affiché sa page"


def test_badge_relecture_affiche_le_compteur(fenetre):
    assert fenetre.pastilles["nav_relecture"].text() == "12"


def test_plans_porte_la_mention_beta(fenetre):
    assert fenetre.pastilles["nav_plans"].text() == "bêta"


def test_carte_etat_cle_configuree_pastille_verte(qtbot, monkeypatch):
    from config import Config
    from trios_qt import theme
    monkeypatch.setattr(Config, "CLAUDE_API_KEY", "sk-xxxx", raising=False)
    monkeypatch.setattr(Config, "CLAUDE_OCR_MODEL", "claude-sonnet-5-5", raising=False)
    jetons = theme.charger_jetons()
    f = FenetrePrincipale(jetons=jetons)
    qtbot.addWidget(f)
    assert "Sonnet" in f.etiquette_modele.text()
    assert "configurée" in f.etiquette_cle.text()
    assert f.couleur_cle == jetons["couleurs"]["succes"]


def test_carte_etat_cle_absente_pastille_orange(qtbot, monkeypatch):
    from config import Config
    from trios_qt import theme
    monkeypatch.setattr(Config, "CLAUDE_API_KEY", "", raising=False)
    jetons = theme.charger_jetons()
    f = FenetrePrincipale(jetons=jetons)
    qtbot.addWidget(f)
    assert "absente" in f.etiquette_cle.text()
    assert f.couleur_cle == jetons["couleurs"]["a_relire"]


def test_definir_cle_api_met_a_jour_la_carte_et_persiste(qtbot, monkeypatch, tmp_path):
    from config import Config
    from trios_qt import reglages, theme
    monkeypatch.setattr(Config, "CLAUDE_API_KEY", "", raising=False)
    reglages.configurer_pour_tests(tmp_path)
    jetons = theme.charger_jetons()
    f = FenetrePrincipale(jetons=jetons)
    qtbot.addWidget(f)
    assert "absente" in f.etiquette_cle.text()        # au départ, aucune clé
    f.definir_cle_api("sk-saisie-dans-apercu")
    assert "configurée" in f.etiquette_cle.text()
    assert f.couleur_cle == jetons["couleurs"]["succes"]
    assert reglages.lire_cle_api() == "sk-saisie-dans-apercu"   # persistée entre sessions


def test_reglages_ouvre_les_types_et_le_breadcrumb_revient(fenetre):
    # « Gérer les types » (Réglages) → sous-page Types ; le fil d'Ariane revient aux Réglages.
    fenetre.aller_a("reglages")
    fenetre.page_reglages.gerer_types.emit()
    assert fenetre.ecran_courant() == "types"
    fenetre.page_types.retour_reglages.emit()
    assert fenetre.ecran_courant() == "reglages"


def test_modifier_un_type_ouvre_les_types_sur_ce_type(fenetre):
    fenetre.page_reglages.modifier_type.emit("REPARTITEUR")
    assert fenetre.ecran_courant() == "types"
    assert fenetre.page_types._nom_courant == "REPARTITEUR"


def test_lancer_des_plans_ouvre_l_ecran_d_attente_avec_la_serie(qtbot, tmp_path):
    # Lancer exige désormais un gabarit (2c) : on isole les réglages, on en fournit un (fichier
    # présent), et on injecte un service factice pour ne pas lancer le vrai pipeline CAD sur un
    # faux fichier. On vérifie que « Lancer » ouvre l'écran d'attente avec la série posée.
    from pathlib import Path

    from trios_qt import reglages
    reglages.configurer_pour_tests(tmp_path)
    gabarit = tmp_path / "gabarit.dxf"
    gabarit.write_text("0\nEOF\n", encoding="utf-8")
    reglages.ecrire_gabarit(str(gabarit))
    creer_application([])
    theme.appliquer_theme(creer_application([]))
    animations.definir_reduction(True)

    class _FauxService:
        def __init__(self, *a, **k):
            self.arrete = False

        def definir_dossier(self, *a, **k):
            pass

        def demarrer(self):
            pass

        def arreter(self):
            self.arrete = True

    f = FenetrePrincipale(points_a_relire=12,
                          fabrique_service_plans=lambda t, p, e: _FauxService())
    qtbot.addWidget(f)
    plan = tmp_path / "P1.pdf"
    f.page_plans.lancer_demande.emit([(Path(plan), tmp_path)], {"max_samples": 180})
    assert f.ecran_courant() == "attente_plan"
    assert "P1.pdf" in f.page_attente_plan.cartes_serie   # la série est posée
    f._arreter_plans()                                     # on arrête le fil de suite
    reglages.configurer_pour_tests(None)
    animations.reinitialiser()
