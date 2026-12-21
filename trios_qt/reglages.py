"""Réglages persistés de l'aperçu Qt (QSettings) : dossier de sortie, chargement de la clé API.

La clé API et les réglages se chargent au démarrage depuis la MÊME source que l'appli actuelle
(variable d'environnement ANTHROPIC_API_KEY → Config.CLAUDE_API_KEY, comme ligne_de_commande.py),
pour que la carte d'état reflète une clé déjà configurée. Les tests isolent QSettings dans un
fichier .ini temporaire (`configurer_pour_tests`) : jamais les réglages réels de l'appli.
"""
import os
from pathlib import Path

from PySide6.QtCore import QSettings

_ORG = "TriosSeconverter"
_APP = "apercu"
_CLE_DOSSIER = "convertir/dossier_sortie"
_CLE_PROFIL_DEFAUT = "lecture/profil_defaut"
_CLE_MODE_LOT_DEFAUT = "lecture/mode_lot_defaut"
_CLE_RELIRE_CACHE = "lecture/relire_cache"
_CLE_MODE_EXPERT = "affichage/mode_expert"
_CLE_GABARIT = "plans/gabarit"
_CLE_DERNIER_DOSSIER = "plans/dernier_dossier"
# _CLE_API : ancien emplacement (clair), lu puis migré, jamais réécrit.
# _CLE_API_PROTEGEE : blob DPAPI base64 (jamais la clé en clair).
_CLE_API = "ocr/cle_api"
_CLE_API_PROTEGEE = "ocr/cle_api_protegee"

# Défini par les tests (configurer_pour_tests) → réglages dans un .ini isolé, jamais le vrai store.
_fichier_test = None


def configurer_pour_tests(dossier):
    """Redirige QSettings vers un .ini isolé (dossier des tests) ; None = réglages réels."""
    global _fichier_test
    _fichier_test = str(Path(dossier) / "apercu_tests.ini") if dossier is not None else None


def _settings():
    if _fichier_test is not None:
        return QSettings(_fichier_test, QSettings.Format.IniFormat)
    return QSettings(_ORG, _APP)


def lire_dossier_sortie():
    return _settings().value(_CLE_DOSSIER, "", type=str)


def ecrire_dossier_sortie(chemin):
    _settings().setValue(_CLE_DOSSIER, chemin or "")


def lire_gabarit():
    """Chemin du gabarit DXF des dossiers de plans (défaut : Config.PLANS_GABARIT)."""
    from config import Config
    return _settings().value(_CLE_GABARIT, Config.PLANS_GABARIT, type=str)


def ecrire_gabarit(chemin):
    _settings().setValue(_CLE_GABARIT, chemin or "")


def lire_dernier_dossier():
    """Chemin du dernier dossier de plans produit (pour préremplir la carte « Dossier »)."""
    return _settings().value(_CLE_DERNIER_DOSSIER, "", type=str)


def ecrire_dernier_dossier(chemin):
    _settings().setValue(_CLE_DERNIER_DOSSIER, chemin or "")


def lire_profil_defaut():
    """Clé du profil de lecture par défaut d'une nouvelle conversion (défaut : « precis »)."""
    return _settings().value(_CLE_PROFIL_DEFAUT, "precis", type=str)


def ecrire_profil_defaut(cle):
    _settings().setValue(_CLE_PROFIL_DEFAUT, cle or "precis")


def lire_mode_lot_defaut():
    """Mode lot (économique) proposé d'office à une nouvelle conversion (défaut : False)."""
    return _settings().value(_CLE_MODE_LOT_DEFAUT, False, type=bool)


def ecrire_mode_lot_defaut(actif):
    _settings().setValue(_CLE_MODE_LOT_DEFAUT, bool(actif))


def lire_relire_cache():
    """Relire même les pages déjà en cache (ignore le cache) ; défaut : False."""
    return _settings().value(_CLE_RELIRE_CACHE, False, type=bool)


def ecrire_relire_cache(actif):
    _settings().setValue(_CLE_RELIRE_CACHE, bool(actif))


def lire_mode_expert():
    """Mode expert : moteurs expérimentaux et outils de diagnostic affichés (défaut : False)."""
    return _settings().value(_CLE_MODE_EXPERT, False, type=bool)


def ecrire_mode_expert(actif):
    _settings().setValue(_CLE_MODE_EXPERT, bool(actif))


def lire_cle_api():
    """Clé API enregistrée par l'aperçu Qt (déchiffrée DPAPI), ou '' si aucune.

    Migre une ancienne clé en clair (`_CLE_API`) vers le blob chiffré, puis l'efface.
    """
    import chiffrement_dpapi
    s = _settings()
    protege = s.value(_CLE_API_PROTEGEE, "", type=str)
    if protege:
        return chiffrement_dpapi.deproteger(protege)
    ancienne = (s.value(_CLE_API, "", type=str) or "").strip()
    if ancienne:
        ecrire_cle_api(ancienne)   # ré-enregistre chiffrée et efface le clair
        return ancienne
    return ""


def ecrire_cle_api(cle):
    """Enregistre la clé API chiffrée (DPAPI), jamais en clair ; vide = efface la clé stockée."""
    import chiffrement_dpapi
    s = _settings()
    s.remove(_CLE_API)   # ne jamais laisser de clé en clair derrière soi
    cle = (cle or "").strip()
    if not cle:
        s.remove(_CLE_API_PROTEGEE)
        return
    try:
        s.setValue(_CLE_API_PROTEGEE, chiffrement_dpapi.proteger(cle))
    except OSError:
        # DPAPI indisponible : on préfère ne rien persister plutôt qu'écrire la clé en clair.
        s.remove(_CLE_API_PROTEGEE)


def charger_cle_api_demarrage():
    """Pose Config.CLAUDE_API_KEY au démarrage si elle est vide, dans l'ordre : clé enregistrée
    par l'aperçu (QSettings) → variable d'environnement ANTHROPIC_API_KEY (comme l'appli actuelle).
    Rend la clé effective (chaîne, vide si aucune). L'ancienne appli ne persiste pas la clé : elle
    est saisie à chaque session ; l'aperçu la mémorise une fois pour toutes.
    """
    from config import Config
    if not getattr(Config, 'CLAUDE_API_KEY', '').strip():
        cle = lire_cle_api().strip() or os.environ.get('ANTHROPIC_API_KEY', '').strip()
        if cle:
            Config.CLAUDE_API_KEY = cle
    return getattr(Config, 'CLAUDE_API_KEY', '') or ''
