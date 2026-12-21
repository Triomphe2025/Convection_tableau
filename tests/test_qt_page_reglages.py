"""Phase 2E étape 3b — écran Réglages (par l'écran) : les réglages agissent, Tester la clé avec un
faux client, la clé jamais en clair, cache vidé après confirmation, mode expert, navigation.

Persistés par trios_qt/reglages.py (QSettings isolés) et relus. Données fabriquées.
"""
import anthropic
import httpx
import pytest

pytest.importorskip("PySide6")

from trios_qt import reglages  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_reglages import PageReglages  # noqa: E402


def _req():
    return httpx.Request("GET", "https://api.anthropic.com/v1/models")


def _fab_ok(cle):
    class C:
        def __init__(self):
            self.models = self

        def list(self):
            return ["m"]
    return C()


def _fab_refus(cle):
    class C:
        def __init__(self):
            self.models = self

        def list(self):
            raise anthropic.AuthenticationError(
                message="x", response=httpx.Response(401, request=_req()), body=None)
    return C()


def _fab_reseau(cle):
    class C:
        def __init__(self):
            self.models = self

        def list(self):
            raise anthropic.APIConnectionError(message="x", request=_req())
    return C()


@pytest.fixture
def page(qtbot, tmp_path):
    from config import Config
    reglages.configurer_pour_tests(tmp_path)
    cle_avant = getattr(Config, "CLAUDE_API_KEY", "")   # évaluer une clé pose cet attribut global
    creer_application([])

    def _fabrique():
        p = PageReglages()
        qtbot.addWidget(p)
        return p
    yield _fabrique
    Config.CLAUDE_API_KEY = cle_avant                   # isolation : pas de fuite entre tests
    reglages.configurer_pour_tests(None)


class TestReglagesAgissent:

    def test_init_reflete_les_valeurs_enregistrees(self, page):
        reglages.ecrire_profil_defaut("difficile")
        reglages.ecrire_mode_lot_defaut(True)
        reglages.ecrire_relire_cache(True)
        p = page()
        assert p.combo_profil.currentData() == "difficile"
        assert p.bascule_lot.isChecked() is True
        assert p.bascule_relire.isChecked() is True

    def test_changer_le_profil_ecrit_le_reglage(self, page):
        p = page()
        index = p.combo_profil.findData("difficile")
        p.combo_profil.setCurrentIndex(index)
        assert reglages.lire_profil_defaut() == "difficile"

    def test_basculer_lot_et_relire_ecrit_le_reglage(self, page):
        p = page()
        p.bascule_lot.setChecked(True)
        p.bascule_relire.setChecked(True)
        assert reglages.lire_mode_lot_defaut() is True
        assert reglages.lire_relire_cache() is True


class TestTesterCleParEcran:

    def test_valide_affiche_et_enregistre(self, page):
        p = page()
        p.champ_cle.setText("sk-ant-bonne")
        p.evaluer_cle(fabrique_client=_fab_ok)
        assert "valide" in p.etiquette_cle.text().lower()
        assert reglages.lire_cle_api() == "sk-ant-bonne"   # enregistrée sur ce PC

    def test_refusee_affiche_sans_enregistrer(self, page):
        p = page()
        p.champ_cle.setText("sk-mauvaise")
        p.evaluer_cle(fabrique_client=_fab_refus)
        assert "refus" in p.etiquette_cle.text().lower()
        assert reglages.lire_cle_api() != "sk-mauvaise"

    def test_pas_de_reseau_affiche_sans_enregistrer(self, page):
        p = page()
        p.champ_cle.setText("sk-ant-bonne")
        p.evaluer_cle(fabrique_client=_fab_reseau)
        assert "réseau" in p.etiquette_cle.text().lower()


class TestCleJamaisEnClair:

    def test_cle_absente_du_fichier_de_reglages(self, page, tmp_path):
        p = page()
        p.champ_cle.setText("sk-ant-SECRET-xyz")
        p.evaluer_cle(fabrique_client=_fab_ok)
        contenu = (tmp_path / "apercu_tests.ini").read_text(encoding="utf-8", errors="ignore")
        assert "sk-ant-SECRET-xyz" not in contenu   # stockée chiffrée (DPAPI), jamais en clair


class TestCacheVider:

    def test_confirme_vide(self, page):
        p = page()
        appels = []
        assert p.vider_cache(confirmer=lambda: True, vider_fn=lambda: appels.append(1)) is True
        assert appels == [1]

    def test_annule_ne_vide_pas(self, page):
        p = page()
        appels = []
        assert p.vider_cache(confirmer=lambda: False, vider_fn=lambda: appels.append(1)) is False
        assert appels == []


class TestSousTextes:

    def test_sous_textes_sous_les_interrupteurs(self, page):
        from PySide6.QtWidgets import QLabel
        p = page()
        textes = {w.text() for w in p.findChildren(QLabel)}
        assert "50 % moins cher, résultat différé." in textes
        assert "Ignore le cache. Utile après un changement de modèle." in textes


class TestModeExpert:

    def test_bascule_persiste_et_montre_l_interface_classique(self, page):
        p = page()
        assert p.bouton_classique.isHidden() is True     # masqué hors mode expert
        p.bascule_expert.setChecked(True)
        assert reglages.lire_mode_expert() is True
        assert p.bouton_classique.isHidden() is False     # révélé en mode expert


class TestNavigationTypes:

    def test_bouton_gerer_types_emet(self, page):
        p = page()
        recus = []
        p.gerer_types.connect(lambda: recus.append(True))
        p.bouton_gerer_types.click()
        assert recus == [True]

    def test_lien_modifier_emet_le_nom(self, page):
        p = page()
        recus = []
        p.modifier_type.connect(recus.append)
        nom = next(iter(p.liens_modifier))
        p.liens_modifier[nom].click()
        assert recus == [nom]
