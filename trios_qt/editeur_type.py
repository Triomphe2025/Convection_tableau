"""Éditeur d'un type de tableau (phase 2E étape 4b) — remplace TemplateEditorDialog (Tkinter).

Modifie les champs du modèle : nom, colonnes et largeurs, champs du pied, mots de reconnaissance
et marque du cartouche (tous des champs du dataclass TableTemplate → persistés et relus par
l'ancien TemplateManager). Un modèle livré s'édite sous un nouveau nom (il reste intact) : le nom
refuse un modèle livré ou un nom déjà pris (sinon _load l'ignorerait au redémarrage). Avant la
première écriture, une copie .bak du fichier est gardée ; après l'écriture, on relit le fichier
pour confirmer (TemplateManager.save avale ses erreurs) et, en cas d'échec, on garde la saisie.
"""
import copy
import shutil
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from template import TableTemplate, TemplateManager

_RESERVES = ("Plan", "Excel", "Journal")   # noms des familles intégrées : jamais un modèle


def _meme_contenu(a, b) -> bool:
    """Deux modèles ont-ils le même contenu éditable (au-delà du seul nom) ?"""
    champs = ("name", "columns", "col_widths", "footer_detect_keywords",
              "footer_extract_fields", "footer_left_label")
    return all(getattr(a, c) == getattr(b, c) for c in champs)


class EditeurType(QDialog):
    """Dialogue d'édition d'un TableTemplate ; enregistrer() valide, sauvegarde et vérifie."""

    enregistre = Signal(str)
    supprime = Signal(str)

    def __init__(self, modele, gestionnaire=None, nom_origine=None, jetons=None, parent=None):
        super().__init__(parent)
        self.setObjectName("editeur_type")
        self.setWindowTitle("Modifier le type")
        self._modele = modele
        self._gestionnaire = gestionnaire or TemplateManager()
        self._nom_origine = nom_origine
        self._construire()
        self._remplir(modele)
        self.bouton_supprimer.setEnabled(self.peut_supprimer())

    def _construire(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 18)
        v.setSpacing(8)
        v.addWidget(QLabel("Nom du type", self))
        self.champ_nom = QLineEdit(self)
        v.addWidget(self.champ_nom)
        v.addWidget(QLabel("Colonnes (une par ligne : NOM = largeur)", self))
        self.champ_colonnes = QPlainTextEdit(self)
        v.addWidget(self.champ_colonnes)
        v.addWidget(QLabel("Champs du pied de page (une par ligne : LIBELLÉ = CLÉ)", self))
        self.champ_pied = QPlainTextEdit(self)
        v.addWidget(self.champ_pied)
        v.addWidget(QLabel("Mots de reconnaissance du pied (un par ligne)", self))
        self.champ_reconnaissance = QPlainTextEdit(self)
        v.addWidget(self.champ_reconnaissance)
        v.addWidget(QLabel("Marque du cartouche", self))
        self.champ_cartouche = QLineEdit(self)
        v.addWidget(self.champ_cartouche)
        self.message = QLabel("", self)
        self.message.setObjectName("etat_cle")
        self.message.setWordWrap(True)
        v.addWidget(self.message)
        actions = QHBoxLayout()
        self.bouton_supprimer = QPushButton("Supprimer", self)
        self.bouton_supprimer.setObjectName("action_secondaire")
        self.bouton_supprimer.clicked.connect(self._sur_supprimer)
        actions.addWidget(self.bouton_supprimer)
        actions.addStretch(1)
        self.bouton_annuler = QPushButton("Annuler", self)
        self.bouton_annuler.setObjectName("action_secondaire")
        self.bouton_annuler.clicked.connect(self.reject)
        actions.addWidget(self.bouton_annuler)
        self.bouton_enregistrer = QPushButton("Enregistrer", self)
        self.bouton_enregistrer.setObjectName("action_principale")
        self.bouton_enregistrer.clicked.connect(self._sur_enregistrer)
        actions.addWidget(self.bouton_enregistrer)
        v.addLayout(actions)

    def _remplir(self, modele) -> None:
        self.champ_nom.setText(modele.name)
        lignes = [f"{c} = {int(modele.col_width(c))}" for c in modele.columns]
        self.champ_colonnes.setPlainText("\n".join(lignes))
        pied = [f"{c.get('label', '')} = {c.get('key', '')}" for c in modele.footer_extract_fields]
        self.champ_pied.setPlainText("\n".join(pied))
        self.champ_reconnaissance.setPlainText("\n".join(modele.footer_detect_keywords))
        self.champ_cartouche.setText(modele.footer_left_label)

    # ── Construction du modèle depuis les champs ──────────────────────
    def construire_modele(self) -> TableTemplate:
        modele = copy.deepcopy(self._modele)
        modele.name = self.champ_nom.text().strip()
        colonnes, largeurs = self._lire_colonnes()
        if colonnes:
            modele.columns = colonnes
            modele.col_widths = largeurs
        champs = self._lire_pied()
        if champs:
            modele.footer_extract_fields = champs
        mots = [m.strip() for m in self.champ_reconnaissance.toPlainText().splitlines()
                if m.strip()]
        if mots:
            modele.footer_detect_keywords = mots
        modele.footer_left_label = self.champ_cartouche.text().strip()
        return modele

    def _lire_colonnes(self):
        colonnes, largeurs = [], {}
        for ligne in self.champ_colonnes.toPlainText().splitlines():
            if not ligne.strip():
                continue
            nom, _, largeur = ligne.partition("=")
            nom = nom.strip()
            if not nom:
                continue
            colonnes.append(nom)
            largeur = largeur.strip()
            if largeur:
                try:
                    largeurs[nom] = float(largeur)
                except ValueError:
                    pass
        return colonnes, largeurs

    def _lire_pied(self):
        champs = []
        for ligne in self.champ_pied.toPlainText().splitlines():
            if not ligne.strip():
                continue
            libelle, _, cle = ligne.partition("=")
            libelle, cle = libelle.strip(), cle.strip()
            if cle or libelle:
                champs.append({"label": libelle or cle, "key": cle or libelle})
        return champs

    # ── Validation et enregistrement ──────────────────────────────────
    def valider_nom(self, nom):
        nom = (nom or "").strip()
        if not nom:
            return False, "Donne un nom au type."
        if self._gestionnaire.est_livre(nom) or nom in _RESERVES:
            return False, f"« {nom} » est un modèle livré : choisis un autre nom (ou Dupliquer)."
        existants = {m.name for m in self._gestionnaire.all()} | set(_RESERVES)
        if nom in existants and nom != self._nom_origine:
            return False, f"« {nom} » existe déjà : choisis un autre nom."
        return True, ""

    def enregistrer(self, sauvegarde_fn=None):
        """(ok, message) : valide le nom, sauvegarde .bak, écrit, puis relit pour confirmer."""
        modele = self.construire_modele()
        ok, message = self.valider_nom(modele.name)
        if not ok:
            self.message.setText(message)
            return False, message
        (sauvegarde_fn or self._sauvegarder_bak)()
        self._gestionnaire.add_or_update(modele)
        # Renommage d'un type utilisateur : retirer l'ancien nom (sinon un doublon reste).
        if self._nom_origine and self._nom_origine != modele.name \
                and not self._gestionnaire.est_livre(self._nom_origine):
            self._gestionnaire.delete(self._nom_origine)
        # Vérifier le CONTENU relu, pas seulement le nom (TemplateManager.save avale ses erreurs,
        # et un type de même nom déjà présent renverrait l'ancienne version).
        if not _meme_contenu(TemplateManager().get(modele.name), modele):
            echec = "L'enregistrement a échoué (rien écrit). Tes modifications sont gardées."
            self.message.setText(echec)
            return False, echec
        self.enregistre.emit(modele.name)
        return True, "Type enregistré."

    @staticmethod
    def _sauvegarder_bak():
        from config import Config
        chemin = Path(Config.MODELES_UTILISATEUR)
        if chemin.exists():
            shutil.copy2(chemin, chemin.with_suffix(chemin.suffix + ".bak"))

    def peut_supprimer(self) -> bool:
        """Vrai pour un type utilisateur existant (pas une copie de livré ni un nouveau type)."""
        return bool(self._nom_origine) and not self._gestionnaire.est_livre(self._nom_origine)

    def supprimer(self, confirmer=None, sauvegarde_fn=None):
        """(ok, message) : supprime le type utilisateur après confirmation (nommant le type)."""
        nom = self._nom_origine
        if not self.peut_supprimer():
            return False, "Ce type ne peut pas être supprimé."
        if confirmer is None:
            confirmer = self._confirmer_suppression
        if not confirmer(nom):
            return False, "Suppression annulée."
        (sauvegarde_fn or self._sauvegarder_bak)()
        self._gestionnaire.delete(nom)
        if nom in {m.name for m in TemplateManager().all()}:
            echec = "La suppression a échoué (rien écrit). Le type est gardé."
            self.message.setText(echec)
            return False, echec
        self.supprime.emit(nom)
        return True, f"« {nom} » supprimé."

    def _confirmer_suppression(self, nom) -> bool:
        from PySide6.QtWidgets import QMessageBox
        reponse = QMessageBox.question(
            self, "Supprimer le type", f"Supprimer le type « {nom} » ? C'est définitif.")
        return reponse == QMessageBox.StandardButton.Yes

    def _sur_supprimer(self):
        ok, _message = self.supprimer()
        if ok:
            self.accept()

    def _sur_enregistrer(self):
        ok, _message = self.enregistrer()
        if ok:
            self.accept()
