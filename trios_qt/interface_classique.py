"""« Ouvrir l'interface classique » (ajout 6, phase 2E) : lance l'exe classique trouvé à côté de
l'exe Qt ; sinon un message clair explique où le mettre. Ne plante jamais. Pur (hors Qt) ; le
lanceur, l'avertisseur et la recherche du chemin s'injectent pour les tests.
"""
import sys
from pathlib import Path

NOM_EXE = "TriosSeconverter.exe"


def chemin_exe_classique():
    """Chemin de l'exe classique à côté de l'exe Qt (gelé) ou dans le projet, ou None."""
    bases = []
    if getattr(sys, "frozen", False):
        bases.append(Path(sys.executable).parent)
    bases.append(Path(__file__).resolve().parent.parent)
    for base in bases:
        candidat = base / NOM_EXE
        if candidat.exists():
            return candidat
    return None


def ouvrir(lanceur=None, prevenir=None, chemin_fn=None):
    """(ok, message) : lance l'exe classique si trouvé, sinon message clair. Ne lève jamais."""
    chemin = (chemin_fn or chemin_exe_classique)()
    if chemin is None:
        message = f"Interface classique introuvable. Placez {NOM_EXE} à côté de ce programme."
        if prevenir is not None:
            prevenir(message)
        return False, message
    try:
        (lanceur or _lancer_detache)(chemin)
    except Exception:
        message = f"Impossible de lancer {NOM_EXE}."
        if prevenir is not None:
            prevenir(message)
        return False, message
    return True, f"{NOM_EXE} lancé."


def _lancer_detache(chemin):
    from PySide6.QtCore import QProcess
    QProcess.startDetached(str(chemin))
