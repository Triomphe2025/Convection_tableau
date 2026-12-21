"""
Configuration pytest — ajoute le répertoire racine du projet au sys.path.
Ce fichier est chargé automatiquement par pytest avant tout test.
Les fichiers de tests n'ont donc plus besoin de sys.path.insert().
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# Les tests Qt tournent sans affichage (machine sans écran, intégration continue) : le greffon
# « offscreen » rend tout hors écran. setdefault laisse un vrai affichage prendre le dessus.
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from config import Config  # noqa: E402

# Les conversions lancées par les tests ne remplissent pas le cache de l'appli de la machine
# (%LOCALAPPDATA%\TriosSeconverter\cache) : dossier temporaire propre à la session de tests.
_CACHE_TESTS = tempfile.TemporaryDirectory(prefix='triosseconverter_cache_tests_')
Config.POSITIONS_CACHE_DOSSIER = Path(_CACHE_TESTS.name)
# Mesures du compteur de lignes (mode ombre) : jamais dans le dossier de l'appli de la machine.
Config.LIGNES_OMBRE_DOSSIER = Path(_CACHE_TESTS.name) / 'ombre_lignes'
# Modèles créés et ajouts au lexique de l'utilisateur : ceux de la machine ne sont ni lus ni
# écrits par les tests.
Config.MODELES_UTILISATEUR = Path(_CACHE_TESTS.name) / 'templates.json'
Config.QUALITE_LEXIQUE_DOSSIER = Path(_CACHE_TESTS.name) / 'lexique'
# Images de travail des conversions : jamais dans le dossier de l'appli de la machine.
Config.TRAVAIL_DOSSIER = Path(_CACHE_TESTS.name) / 'travail'
# Cache des lectures Claude : dossier temporaire, et coupé par défaut pour les tests (ceux
# du cache l'activent explicitement) — les autres tests ne sont pas perturbés.
Config.CLAUDE_CACHE_DOSSIER = Path(_CACHE_TESTS.name) / 'cache_claude'
Config.CLAUDE_CACHE_LECTURES = False
# Estimation : les moyennes par modèle ne se calculent jamais sur les journaux ni les
# statistiques de lecture de la machine (ni n'y sont écrites par les conversions des tests).
Config.ESTIMATION_JOURNAUX_DOSSIER = Path(_CACHE_TESTS.name) / 'journaux'
Config.ESTIMATION_STATS_FICHIER = Path(_CACHE_TESTS.name) / 'statistiques_lecture.jsonl'

# Réglages Qt (dossier de sortie…) : .ini isolé dans le dossier des tests, JAMAIS le vrai store
# de l'appli (une valeur de test « C:\sortie » y avait fuité). Sans PySide6, rien à isoler.
try:
    from trios_qt import reglages as _reglages
    _reglages.configurer_pour_tests(Path(_CACHE_TESTS.name))
except Exception:
    pass

import hashlib  # noqa: E402
import shutil  # noqa: E402

import pytest  # noqa: E402

import data_dictionary  # noqa: E402

FICHIERS_DICTIONNAIRE = (data_dictionary.DICT_FILE, data_dictionary.DICT_FILE_PENDING)


def empreinte_dictionnaires():
    """Empreinte des vrais fichiers du dictionnaire (absent = None)."""
    return {f.name: hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None
            for f in FICHIERS_DICTIONNAIRE}


EMPREINTE_AVANT_TESTS = empreinte_dictionnaires()


@pytest.fixture(scope='session', autouse=True)
def dictionnaire_temporaire(tmp_path_factory):
    """Les tests travaillent sur une copie du dictionnaire, jamais sur le vrai fichier.

    Une validation enrichissait le dictionnaire (supprimé depuis) : une suite de tests avait
    écrit ses valeurs fabriquées dans data_dictionary.json ; plus aucun test ne le peut.
    """
    dossier = tmp_path_factory.mktemp('dictionnaire')
    copies = []
    for vrai in FICHIERS_DICTIONNAIRE:
        copie = dossier / vrai.name
        if vrai.exists():
            shutil.copyfile(vrai, copie)
        copies.append(copie)
    anciens = (data_dictionary.DataDictionary.__init__.__defaults__,
               data_dictionary.PendingDictionary.__init__.__defaults__)
    data_dictionary.DataDictionary.__init__.__defaults__ = (copies[0],)
    data_dictionary.PendingDictionary.__init__.__defaults__ = (copies[1],)
    data_dictionary._global_dict = None
    data_dictionary._global_pending = None
    yield dossier
    (data_dictionary.DataDictionary.__init__.__defaults__,
     data_dictionary.PendingDictionary.__init__.__defaults__) = anciens
    data_dictionary._global_dict = None
    data_dictionary._global_pending = None
    assert empreinte_dictionnaires() == EMPREINTE_AVANT_TESTS, \
        "la suite de tests a modifié le vrai data_dictionary.json"


@pytest.fixture
def empreintes_dictionnaire():
    """(empreinte avant la suite, fonction qui relit l'empreinte des vrais fichiers)."""
    return EMPREINTE_AVANT_TESTS, empreinte_dictionnaires


@pytest.fixture(autouse=True)
def _reglages_qt_isoles(tmp_path):
    """Chaque test part d'un .ini de réglages Qt vierge (dossier/clé API), et l'état global est
    restauré : un test qui persiste une clé ne la fait pas lire par le test suivant."""
    try:
        from trios_qt import reglages
    except Exception:
        yield
        return
    ancien = reglages._fichier_test
    reglages.configurer_pour_tests(tmp_path)
    yield
    reglages._fichier_test = ancien


# ── Garde-fou anti-blocage de la suite ───────────────────────────────────────────────────────
# Une boîte de dialogue MODALE (QMessageBox.information/question…, QFileDialog.getOpenFileName…)
# attend un clic. En mode « offscreen », personne ne peut cliquer : le test reste bloqué pour
# toujours et toute la suite se fige. Pendant les tests, ces fonctions lèvent donc une erreur
# claire au lieu d'attendre. Un test qui veut vraiment passer par un dialogue le remplace
# lui-même avec monkeypatch (son remplacement passe après celui-ci).
# Ouvrir un fichier ou un dossier dans Windows (QDesktopServices.openUrl, os.startfile) est
# neutralisé et noté, pour qu'un test ne lance jamais AutoCAD, Excel ou l'Explorateur.

class DialogueModalPendantUnTest(RuntimeError):
    """Un dialogue modal a été ouvert pendant un test sans être remplacé."""


@pytest.fixture(autouse=True)
def _aucun_dialogue_bloquant(monkeypatch):
    try:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QFileDialog, QMessageBox
    except Exception:
        yield []
        return

    def _refuser(classe, nom):
        def _remplacant(*args, **kwargs):
            titre = next((a for a in args if isinstance(a, str)), '')
            raise DialogueModalPendantUnTest(
                f"{classe}.{nom}(« {titre} ») ouvert pendant un test : il attendrait un clic "
                "et bloquerait la suite. Remplace-le dans le test avec monkeypatch.")
        return _remplacant

    for nom in ('information', 'warning', 'critical', 'question', 'about'):
        monkeypatch.setattr(QMessageBox, nom, _refuser('QMessageBox', nom))
    for nom in ('getOpenFileName', 'getOpenFileNames', 'getSaveFileName',
                'getExistingDirectory'):
        monkeypatch.setattr(QFileDialog, nom, _refuser('QFileDialog', nom))

    ouverts = []

    def _ouvrir_url(url, *args, **kwargs):
        ouverts.append(url)
        return True

    monkeypatch.setattr(QDesktopServices, 'openUrl', _ouvrir_url)
    monkeypatch.setattr(os, 'startfile', lambda chemin, *a, **k: ouverts.append(chemin),
                        raising=False)
    yield ouverts


# Filet de sécurité : si un test se bloque quand même (fil qui ne se termine pas, attente sans
# fin), pytest-timeout l'arrête au bout de 5 minutes et affiche OÙ il était bloqué, au lieu de
# figer la suite. Installation : pip install pytest-timeout. Un test peut demander plus avec
# @pytest.mark.timeout(N).
def pytest_collection_modifyitems(config, items):
    if not config.pluginmanager.hasplugin('timeout'):
        return
    for item in items:
        if item.get_closest_marker('timeout') is None:
            item.add_marker(pytest.mark.timeout(300))


def pytest_report_header(config):
    if not config.pluginmanager.hasplugin('timeout'):
        return ("pytest-timeout absent : un test bloqué figera la suite "
                "(installe-le : pip install pytest-timeout)")
    return None
