"""Actions Lexique de l'écran Réglages (phase 2E étape 5), pur (hors Qt).

Ajouter un Excel corrigé réutilise lexique_reference.ajouter_au_lexique (aucun second stockage) et
rend un message clair au lieu de lever. Les formes retenues depuis la Relecture sont lues dans la
feuille « Retenues » de lexique_utilisateur.xlsx (écrite par lexique_reference.retenir_forme).
"""
from pathlib import Path


def ajouter(source, ajouter_fn=None):
    """(ok, message) : copie un Excel corrigé dans le lexique. Ne lève jamais."""
    import lexique_reference
    try:
        bilan = (ajouter_fn or lexique_reference.ajouter_au_lexique)(Path(source))
    except FileExistsError:
        return False, "Un fichier du même nom est déjà dans le lexique."
    except ValueError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"Ajout impossible : {exc}"
    ajoutees = bilan.get("ajoutees", bilan.get("formes", 0))
    return True, f"{ajoutees} forme(s) ajoutée(s) au lexique."


def chemin_lexique_utilisateur():
    """Chemin de lexique_utilisateur.xlsx (formes retenues à la relecture), existant ou non."""
    from config import Config
    return Path(Config.QUALITE_LEXIQUE_DOSSIER) / "lexique_utilisateur.xlsx"


def formes_retenues(chemin=None):
    """Liste des formes retenues à la relecture (feuille « Retenues »), ou [] si aucune."""
    import openpyxl
    chemin = Path(chemin) if chemin is not None else chemin_lexique_utilisateur()
    if not chemin.exists():
        return []
    try:
        wb = openpyxl.load_workbook(chemin, read_only=True)
    except Exception:
        return []
    if "Retenues" not in wb.sheetnames:
        wb.close()
        return []
    lignes = list(wb["Retenues"].iter_rows(values_only=True))
    wb.close()
    formes = []
    for ligne in lignes[1:]:                       # la 1re ligne est l'en-tête
        colonne, lue, retenue, *reste = list(ligne) + [None, None, None]
        formes.append({"colonne": colonne or "", "valeur_lue": lue or "",
                       "valeur_retenue": retenue or "", "date": (reste[0] or "")})
    return formes
