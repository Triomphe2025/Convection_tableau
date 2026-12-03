"""Relecture (phase 2D) : lit `<nom>_points.json`, suit l'état de chaque point (À voir, Gardé,
Corrigé, Passé) et écrit les corrections dans le classeur — module pur, sans Qt.

Seule l'écriture (sur action de l'utilisateur) modifie un classeur, et d'abord une copie de
sauvegarde `<nom>_avant_relecture.xlsx` est faite une fois. La mise en forme des autres cellules
est conservée (openpyxl relit le classeur). Un classeur verrouillé (ouvert dans Excel) lève
`VerrouError` sans perdre la relecture (l'état est déjà dans le json). La régénération d'une image
de page depuis le PDF est fournie pour l'interface (fil de travail).
"""
import json
import shutil
from datetime import datetime
from pathlib import Path

A_VOIR = "a_voir"
GARDE = "garde"
CORRIGE = "corrige"
PASSE = "passe"
_TRAITES_AVEC_ECRITURE = (GARDE, CORRIGE)   # retirent l'orange + commentaire ; PASSE : tel quel
_SUFFIXE_BACKUP = "_avant_relecture"


class VerrouError(Exception):
    """Le classeur est verrouillé (probablement ouvert dans Excel) : écriture impossible."""


def compter_a_voir_cellules(source) -> int:
    """Points de cellule encore « À voir » d'un points.json (chemin ou enveloppe déjà lue)."""
    env = source if isinstance(source, dict) else json.loads(Path(source).read_text("utf-8"))
    return sum(1 for p in env.get("points", [])
               if p.get("cellule_excel") and p.get("etat") == A_VOIR)


def points_pour(chemin):
    """Le `<nom>_points.json` d'un chemin donné (un .json tel quel, sinon le frère d'un Excel)."""
    p = Path(chemin)
    if p.suffix.lower() == ".json":
        return p
    frere = p.with_name(f"{p.stem}_points.json")
    return frere if frere.exists() else None


class Relecture:
    """État de relecture d'un document, persisté dans son `<nom>_points.json`."""

    def __init__(self, chemin_points):
        self._chemin = Path(chemin_points)
        self._data = json.loads(self._chemin.read_text(encoding="utf-8"))

    @property
    def enveloppe(self) -> dict:
        return self._data

    def points(self) -> list:
        return self._data.get("points", [])

    def point(self, pid: str) -> dict:
        for p in self.points():
            if p.get("id") == pid:
                return p
        raise KeyError(pid)

    def total(self) -> int:
        return len(self.points())

    def a_voir(self) -> int:
        return sum(1 for p in self.points() if p.get("etat") == A_VOIR)

    def a_voir_cellules(self) -> int:
        return sum(1 for p in self.points()
                   if p.get("cellule_excel") and p.get("etat") == A_VOIR)

    def traites(self) -> int:
        return sum(1 for p in self.points() if p.get("etat") != A_VOIR)

    # ── Décisions (persistées à chaque fois) ─────────────────────────
    def garder(self, pid: str) -> None:
        self._maj(pid, GARDE)

    def corriger(self, pid: str, valeur) -> None:
        self._maj(pid, CORRIGE, valeur)

    def passer(self, pid: str) -> None:
        self._maj(pid, PASSE)

    def appliquer(self, pid: str, valeurs: dict) -> None:
        """Décision depuis l'écran avec la ligne tapée : Corrigé si la cellule douteuse a changé,
        sinon Gardé. `valeurs` = {colonne: texte} de toute la ligne (les autres cellules modifiées
        sont écrites aussi). La valeur tapée l'emporte sur la suggestion."""
        p = self.point(pid)
        douteuse = p.get("colonne")
        origine = "" if p.get("valeur") is None else str(p["valeur"])
        nouvelle = valeurs.get(douteuse, origine) if valeurs else origine
        p["valeurs_ligne"] = dict(valeurs or {})
        if str(nouvelle) != origine:
            p["etat"] = CORRIGE
            p["valeur_corrigee"] = nouvelle
        else:
            p["etat"] = GARDE
            p.pop("valeur_corrigee", None)
        self._ecrire()

    def _maj(self, pid: str, etat: str, valeur=None) -> None:
        p = self.point(pid)
        p["etat"] = etat
        if valeur is not None:
            p["valeur_corrigee"] = valeur
        self._ecrire()

    def _ecrire(self) -> None:
        self._chemin.write_text(json.dumps(self._data, ensure_ascii=False, indent=1),
                                encoding="utf-8")

    # ── Lecture de la ligne complète (contexte de la cellule douteuse) ──
    def colonnes(self) -> list:
        """Colonnes du modèle de tableau (en-têtes de la ligne), ou []."""
        from template import TemplateManager
        try:
            return list(TemplateManager().get(self._data.get("modele")).columns)
        except Exception:
            return []

    def valeurs_retenues_voisines(self, point: dict) -> dict:
        """{colonne: valeur retenue} des autres points DÉJÀ DÉCIDÉS de la même ligne — pour
        afficher leur valeur retenue (pas l'ancienne) quand on ouvre un point voisin."""
        from openpyxl.utils.cell import coordinate_to_tuple
        coord = point.get("cellule_excel")
        if not coord:
            return {}
        try:
            rangee = coordinate_to_tuple(coord)[0]
        except Exception:
            return {}
        res = {}
        for autre in self.points():
            if autre is point or not autre.get("cellule_excel"):
                continue
            if autre.get("etat") == A_VOIR:
                continue
            try:
                if coordinate_to_tuple(autre["cellule_excel"])[0] != rangee:
                    continue
            except Exception:
                continue
            col = autre.get("colonne")
            if not col:
                continue
            if autre.get("etat") == CORRIGE and autre.get("valeur_corrigee") is not None:
                res[col] = str(autre["valeur_corrigee"])
            else:
                res[col] = "" if autre.get("valeur") is None else str(autre["valeur"])
        return res

    def ligne_du_point(self, point: dict, feuille: str = "Borniers"):
        """(colonnes, valeurs) de la ligne entière du point, lue dans l'Excel ; ([], []) sinon."""
        coord = point.get("cellule_excel")
        cols = self.colonnes()
        chemin = self.chemin_excel()
        if not coord or not cols or not chemin.exists():
            return [], []
        from openpyxl import load_workbook
        from openpyxl.utils.cell import coordinate_to_tuple
        rangee = coordinate_to_tuple(coord)[0]
        wb = load_workbook(chemin, read_only=True, data_only=True)
        try:
            ws = wb[feuille] if feuille in wb.sheetnames else wb.active
            valeurs = [ws.cell(row=rangee, column=i + 1).value for i in range(len(cols))]
        finally:
            wb.close()
        return cols, ["" if v is None else str(v) for v in valeurs]

    # ── Écriture dans l'Excel ────────────────────────────────────────
    def chemin_excel(self) -> Path:
        return Path(self._data.get("excel", ""))

    def chemin_backup(self, excel=None) -> Path:
        x = Path(excel) if excel else self.chemin_excel()
        return x.with_name(x.stem + _SUFFIXE_BACKUP + x.suffix)

    def enregistrer_excel(self, excel=None, feuille: str = "Borniers") -> dict:
        """Écrit les points Gardé/Corrigé ; rend {ecrites, conflits:[id]}. Copie de sauvegarde une
        seule fois. Un point déjà écrit à l'identique (`ecrit_le` + signature) est ignoré (pas de
        2e « Relu le… »). Garde-fou (points pas encore écrits seulement) : une cellule qui ne porte
        plus sa valeur d'origine (Excel retouché) n'est pas écrite, son point repasse À voir."""
        from openpyxl import load_workbook
        from openpyxl.comments import Comment
        chemin = Path(excel) if excel else self.chemin_excel()
        if not chemin.exists():
            raise FileNotFoundError(chemin)
        backup = self.chemin_backup(chemin)
        if not backup.exists():
            shutil.copy2(chemin, backup)
        wb = load_workbook(chemin)
        ws = wb[feuille] if feuille in wb.sheetnames else wb.active
        cols = self.colonnes()
        proprietaires = self._proprietaires()
        date = datetime.now().strftime("%d/%m/%Y")
        conflits, ecrites = [], 0
        for p in self.points():
            coord = p.get("cellule_excel")
            if not coord or p.get("etat") not in _TRAITES_AVEC_ECRITURE:
                continue
            signature = [p.get("etat"), p.get("valeur_corrigee")]
            if p.get("ecrit_le") and p.get("ecrit_signature") == signature:
                continue                             # déjà écrit à l'identique : pas de relecture
            cellule = ws[coord]
            origine = "" if p.get("valeur") is None else str(p["valeur"])
            actuelle = "" if cellule.value is None else str(cellule.value)
            if not p.get("ecrit_le") and actuelle != origine:   # garde-fou : non écrit + retouché
                p["etat"] = A_VOIR
                p.pop("valeur_corrigee", None)
                conflits.append(p.get("id"))
                continue
            corrige = p.get("etat") == CORRIGE and p.get("valeur_corrigee") is not None
            if corrige:
                cellule.value = p["valeur_corrigee"]
            self._ecrire_autres_cellules(ws, cols, p, coord, proprietaires)
            cellule.fill = self._fond_de_la_ligne(ws, cols, coord, proprietaires)
            marque = (f"corrigé, lu à l'origine : {origine}" if corrige else "gardé")
            ancien = cellule.comment.text + "\n" if cellule.comment else ""
            cellule.comment = Comment(f"{ancien}Relu le {date} — {marque}", "Relecture")
            p["ecrit_le"] = date
            p["ecrit_signature"] = signature
            ecrites += 1
        self._ecrire()                              # persiste les éventuels retours « À voir »
        try:
            wb.save(chemin)
        except PermissionError as exc:
            raise VerrouError(
                "Le classeur est ouvert dans Excel : ferme-le puis réessaie. "
                "La relecture en cours est conservée.") from exc
        return {"ecrites": ecrites, "conflits": conflits}

    def _proprietaires(self) -> dict:
        # {(ligne, colonne): id du point} — la cellule d'un point n'est écrite que par ce point.
        from openpyxl.utils.cell import coordinate_to_tuple
        res = {}
        for p in self.points():
            coord = p.get("cellule_excel")
            col = p.get("colonne")
            if not coord or not col:
                continue
            try:
                res[(coordinate_to_tuple(coord)[0], col)] = p.get("id")
            except Exception:
                continue
        return res

    @staticmethod
    def _ecrire_autres_cellules(ws, cols, p, coord, proprietaires=None) -> None:
        # Seules les cellules modifiées dans CE point (valeurs_ligne) sont écrites ; jamais la
        # cellule douteuse d'un autre point (sa décision à lui compte).
        from openpyxl.utils.cell import coordinate_to_tuple
        valeurs = p.get("valeurs_ligne") or {}
        if not cols or not valeurs:
            return
        proprietaires = proprietaires or {}
        rangee = coordinate_to_tuple(coord)[0]
        for k, colonne in enumerate(cols):
            if colonne == p.get("colonne") or colonne not in valeurs:
                continue
            autre = proprietaires.get((rangee, colonne))
            if autre is not None and autre != p.get("id"):
                continue
            ws.cell(row=rangee, column=k + 1).value = valeurs[colonne]

    @staticmethod
    def _fond_de_la_ligne(ws, cols, coord, proprietaires=None):
        # Fond d'une cellule normale de la même ligne ; une cellule d'un autre point n'est pas
        # normale (son orange ne doit pas déteindre). Sinon « aucun fond ».
        from copy import copy

        from openpyxl.styles import PatternFill
        from openpyxl.utils.cell import coordinate_to_tuple
        proprietaires = proprietaires or {}
        rangee, col_douteuse = coordinate_to_tuple(coord)
        for k in range(len(cols) or 0):
            if k + 1 == col_douteuse or (rangee, cols[k]) in proprietaires:
                continue
            fond = ws.cell(row=rangee, column=k + 1).fill
            if fond is not None and fond.patternType:
                return copy(fond)
        return PatternFill(fill_type=None)


def regenerer_image_page(pdf, page, destination, zoom=2.0) -> Path:
    """Rend une page du PDF en PNG (pour l'extrait de scan quand l'image de travail a disparu).
    Rend le chemin produit, ou lève — l'appelant l'exécute dans un fil de travail."""
    import fitz
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(str(pdf)) as doc:
        if not 0 < page <= len(doc):
            raise ValueError(f"page {page} hors du document ({len(doc)} pages)")
        import fitz as _f
        doc[page - 1].get_pixmap(matrix=_f.Matrix(zoom, zoom)).save(str(destination))
    return destination
