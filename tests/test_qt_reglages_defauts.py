"""Phase 2E étape 3a — réglages par défaut persistés et leur effet sur l'écran Convertir.

Profil de lecture par défaut, mode lot par défaut, « relire même les pages en cache » : conservés
entre sessions (QSettings isolés) et appliqués à toute nouvelle ligne de l'écran Convertir. Le
stockage réutilise trios_qt/reglages.py (pas de second stockage). Données fabriquées.
"""
import pytest

pytest.importorskip("PySide6")

from trios_qt import reglages  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_convertir import PageConvertir  # noqa: E402


class TestStockageDefauts:

    def test_profil_mode_lot_relire_persistent_entre_sessions(self, tmp_path):
        reglages.configurer_pour_tests(tmp_path)
        reglages.ecrire_profil_defaut("difficile")
        reglages.ecrire_mode_lot_defaut(True)
        reglages.ecrire_relire_cache(True)
        # Relecture depuis le .ini isolé = ce que verrait une nouvelle session.
        assert reglages.lire_profil_defaut() == "difficile"
        assert reglages.lire_mode_lot_defaut() is True
        assert reglages.lire_relire_cache() is True

    def test_defauts_hors_tout_reglage(self, tmp_path):
        reglages.configurer_pour_tests(tmp_path)   # dossier neuf, aucune valeur
        assert reglages.lire_profil_defaut() == "precis"
        assert reglages.lire_mode_lot_defaut() is False
        assert reglages.lire_relire_cache() is False


class TestConvertirPrerempli:

    def _fichier(self, tmp_path):
        f = tmp_path / "x.pdf"
        f.write_bytes(b"%PDF-1.4\n%%EOF\n")
        return str(f)

    def test_un_reglage_modifie_change_une_nouvelle_ligne(self, qtbot, tmp_path):
        reglages.configurer_pour_tests(tmp_path)
        reglages.ecrire_profil_defaut("difficile")
        reglages.ecrire_mode_lot_defaut(True)
        creer_application([])
        page = PageConvertir()
        qtbot.addWidget(page)
        page.modele.ajouter(self._fichier(tmp_path))   # le modèle de l'écran Convertir
        ligne = page.modele.ligne(0)
        assert ligne.profil_cle == "difficile"
        assert ligne.lot is True

    def test_sans_reglage_profil_precis_et_lot_automatique(self, qtbot, tmp_path):
        reglages.configurer_pour_tests(tmp_path)
        creer_application([])
        page = PageConvertir()
        qtbot.addWidget(page)
        page.modele.ajouter(self._fichier(tmp_path))
        ligne = page.modele.ligne(0)
        assert ligne.profil_cle == "precis"
        assert ligne.lot is None        # None = lot_propose décide (comportement d'avant)


class TestRelireCacheTransmis:
    """« Relire même les pages en cache » pose Config.CLAUDE_FORCER_RELECTURE au lancement."""

    def _fenetre(self, qtbot):
        from trios_qt import animations, theme
        from trios_qt.fenetre import FenetrePrincipale
        app = creer_application([])
        theme.appliquer_theme(app)
        animations.definir_reduction(True)
        f = FenetrePrincipale()
        qtbot.addWidget(f)
        return f

    def test_active_force_la_relecture(self, qtbot, tmp_path):
        from config import Config
        from trios_qt import animations
        reglages.configurer_pour_tests(tmp_path)
        reglages.ecrire_relire_cache(True)
        ancien = Config.CLAUDE_FORCER_RELECTURE
        try:
            f = self._fenetre(qtbot)
            Config.CLAUDE_FORCER_RELECTURE = False   # état opposé avant lancement
            f._lancer_conversion()                   # pas de fichier prêt ; le réglage s'applique
            assert Config.CLAUDE_FORCER_RELECTURE is True
        finally:
            Config.CLAUDE_FORCER_RELECTURE = ancien
            animations.reinitialiser()

    def test_inactive_ne_force_pas(self, qtbot, tmp_path):
        from config import Config
        from trios_qt import animations
        reglages.configurer_pour_tests(tmp_path)
        reglages.ecrire_relire_cache(False)
        ancien = Config.CLAUDE_FORCER_RELECTURE
        try:
            f = self._fenetre(qtbot)
            Config.CLAUDE_FORCER_RELECTURE = True    # état opposé : prouve qu'on lit le réglage
            f._lancer_conversion()
            assert Config.CLAUDE_FORCER_RELECTURE is False
        finally:
            Config.CLAUDE_FORCER_RELECTURE = ancien
            animations.reinitialiser()
