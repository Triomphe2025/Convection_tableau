"""Carte « Dossier » (étape 2c) : saisie des champs du dossier de plans (PGDG + liste des folios).

Les champs du cartouche 133 sont GÉNÉRÉS depuis les attributs du gabarit (cad.dossier_plans
.attributs_gabarit) ; on saisit aussi le titre, les indices de garde/sommaire, l'historique et,
par folio, la désignation et l'indice. Le bouton « Reprendre depuis un dossier existant » relit un
dossier (cad.dossier_plans.reprendre_dossier) et pré-remplit le formulaire. `champs()` rend le
dictionnaire attendu par `assembler_dossier`. Affichage uniquement, zéro logique métier ici.
"""
from PySide6.QtWidgets import (
    QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from cad import dossier_plans as dp

# Étiquette lisible par nom de champ du cartouche 133 (à défaut : le nom brut).
_ETIQUETTES = {
    "titre": "Titre", "ref": "Référence principale", "ref_fournisseur": "Réf. fournisseur",
    "niveau": "Niveau de maintenance", "nom": "Nom de fichier", "format": "Format",
    "echelle": "Échelle", "annee": "Année de remplacement", "revision": "Révision",
    "valideur": "Validé par", "dessinateur": "Dessinateur",
}


class CarteDossier(QFrame):
    """Formulaire du dossier ; `champs()` → dict pour assembler_dossier ; `remplir(champs)`."""

    def __init__(self, gabarit_path="", nb_plans=0, parent=None):
        super().__init__(parent)
        self.setObjectName("carte_etat")
        self._gabarit = gabarit_path
        self._champs_133 = self._lire_champs_133(gabarit_path)
        self._editeurs_133 = {}
        self._construire(nb_plans)

    @staticmethod
    def _lire_champs_133(gabarit_path):
        if gabarit_path:
            try:
                return dp.attributs_gabarit(gabarit_path)
            except Exception:
                pass
        return {c: t for c, t in dp.Config.PLANS_CARTOUCHE_GARDE_TAGS.items()}

    def _construire(self, nb_plans):
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 14, 20, 14)
        v.setSpacing(8)
        titre = QLabel("Dossier", self)
        titre.setObjectName("carte_titre")
        v.addWidget(titre)

        form = QFormLayout()
        self.champ_titre = QLineEdit(self)
        form.addRow("Titre du document", self.champ_titre)
        for champ in self._champs_133:
            if champ == "titre":                      # le titre du document est saisi à part
                continue
            editeur = QLineEdit(self)
            self._editeurs_133[champ] = editeur
            form.addRow(_ETIQUETTES.get(champ, champ), editeur)
        self.champ_indice_garde = QLineEdit(self)
        form.addRow("Indice page de garde", self.champ_indice_garde)
        self.champ_indice_sommaire = QLineEdit(self)
        form.addRow("Indice liste des folios", self.champ_indice_sommaire)
        v.addLayout(form)

        v.addWidget(QLabel("Historique (une ligne par révision : édition | date | texte)", self))
        self.champ_historique = QPlainTextEdit(self)
        self.champ_historique.setFixedHeight(70)
        v.addWidget(self.champ_historique)

        v.addWidget(QLabel("Folios (désignation et indice par plan)", self))
        entete = QHBoxLayout()
        lab_d = QLabel("Désignation", self)
        lab_d.setObjectName("sous_titre_ecran")
        lab_i = QLabel("Indice", self)
        lab_i.setObjectName("sous_titre_ecran")
        entete.addWidget(lab_d, 1)
        entete.addWidget(lab_i, 0)
        v.addLayout(entete)
        self._folios_conteneur = QWidget(self)
        self._folios_layout = QVBoxLayout(self._folios_conteneur)
        self._folios_layout.setContentsMargins(0, 0, 0, 0)
        self._folios_layout.setSpacing(4)
        self._folios_rows = []
        v.addWidget(self._folios_conteneur)
        self.definir_nb_plans(nb_plans)

        self.bouton_reprendre = QPushButton("Reprendre depuis un dossier existant…", self)
        self.bouton_reprendre.setObjectName("action_secondaire")
        self.bouton_reprendre.clicked.connect(self._reprendre)
        ligne = QHBoxLayout()
        ligne.addWidget(self.bouton_reprendre)
        ligne.addStretch(1)
        v.addLayout(ligne)

    def definir_nb_plans(self, nb):
        """Ajuste le nombre de lignes de folios (un par plan) ; garde les saisies déjà faites."""
        while len(self._folios_rows) < nb:
            ligne = QHBoxLayout()
            designation = QLineEdit(self._folios_conteneur)
            indice = QLineEdit(self._folios_conteneur)
            indice.setFixedWidth(90)
            ligne.addWidget(designation, 1)
            ligne.addWidget(indice, 0)
            self._folios_layout.addLayout(ligne)
            self._folios_rows.append((designation, indice))
        while len(self._folios_rows) > nb:
            designation, indice = self._folios_rows.pop()
            designation.deleteLater()
            indice.deleteLater()

    # ── Lecture / écriture du formulaire ──────────────────────────────
    def champs(self):
        """Dictionnaire des champs saisis, prêt pour `assembler_dossier(..., pages_garde=True)`."""
        c133 = {champ: e.text() for champ, e in self._editeurs_133.items()}
        folios = [{"designation": d.text(), "indice": i.text()} for d, i in self._folios_rows]
        return {
            "titre": self.champ_titre.text(),
            "ref_principal": c133.get("ref", ""),
            "cartouche_133": c133,
            "indice_garde": self.champ_indice_garde.text(),
            "indice_sommaire": self.champ_indice_sommaire.text(),
            "historique": self._lire_historique(),
            "folios": folios,
        }

    def remplir(self, champs):
        """Pré-remplit le formulaire depuis un `champs` (bouton « Reprendre »)."""
        self.champ_titre.setText(champs.get("titre", ""))
        c133 = champs.get("cartouche_133", {})
        for champ, e in self._editeurs_133.items():
            e.setText(c133.get(champ, ""))
        self.champ_indice_garde.setText(champs.get("indice_garde", ""))
        self.champ_indice_sommaire.setText(champs.get("indice_sommaire", ""))
        lignes = [" | ".join((h.get("edition", ""), h.get("date", ""), h.get("texte", "")))
                  for h in champs.get("historique", [])]
        self.champ_historique.setPlainText("\n".join(lignes))
        folios = champs.get("folios", [])
        self.definir_nb_plans(len(folios))
        for (designation, indice), f in zip(self._folios_rows, folios):
            designation.setText(f.get("designation", ""))
            indice.setText(f.get("indice", ""))

    def _reprendre(self):
        chemin, _ = QFileDialog.getOpenFileName(self, "Reprendre depuis un dossier existant", "",
                                                "Dossier DXF (*.dxf)")
        if chemin:
            self.remplir(dp.reprendre_dossier(chemin))

    def _lire_historique(self):
        lignes = []
        for brut in self.champ_historique.toPlainText().splitlines():
            if not brut.strip():
                continue
            parts = [p.strip() for p in brut.split("|")]
            parts += [""] * (3 - len(parts))
            lignes.append({"edition": parts[0], "date": parts[1], "texte": parts[2]})
        return lignes
