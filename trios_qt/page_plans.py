"""Écran Plans → DXF (phase 2F) : file de plans + choix de finesse, lance la vectorisation.

Finesse en trois niveaux (Rapide / Standard / Précis) → paramètres internes (trios_qt.plans) ;
en Mode expert, « nombre de points » et « seuil texte » restent réglables (ils priment sur le
niveau). « Lancer » émet (travaux, params) ; la fenêtre démarre ServicePlans et montre l'écran
d'attente. Aucun calcul ici.
"""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QVBoxLayout, QWidget,
)

from trios_qt import plans, reglages, theme


class PagePlans(QWidget):
    """Accueil Plans → DXF ; lancer_demande(travaux, params) part vers l'écran d'attente."""

    lancer_demande = Signal(list, dict)

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_plans")
        self._jetons = jetons or theme.charger_jetons()
        self._niveau = "standard"
        self._construire()

    def _construire(self) -> None:
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 24, 28, 20)
        colonne.setSpacing(14)
        titre = QLabel("Plans → DXF", self)
        titre.setObjectName("titre_ecran")
        colonne.addWidget(titre)
        sous = QLabel("Vectorise des plans scannés en DXF AutoCAD. Ajoute une série, choisis la "
                      "finesse, puis lance.", self)
        sous.setObjectName("sous_titre_ecran")
        sous.setWordWrap(True)
        colonne.addWidget(sous)

        self.liste = QListWidget(self)
        self.liste.setObjectName("relecture_liste")
        colonne.addWidget(self.liste, 1)
        ajouter = QPushButton("Ajouter des plans…", self)
        ajouter.setObjectName("action_secondaire")
        ajouter.clicked.connect(self._ajouter)
        colonne.addWidget(ajouter, 0, Qt.AlignmentFlag.AlignLeft)

        colonne.addWidget(self._carte_finesse())
        self.bouton_lancer = QPushButton("Lancer la vectorisation", self)
        self.bouton_lancer.setObjectName("action_principale")
        self.bouton_lancer.clicked.connect(self._lancer)
        colonne.addWidget(self.bouton_lancer, 0, Qt.AlignmentFlag.AlignLeft)
        colonne.addStretch(1)

    def _carte_finesse(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(20, 14, 20, 14)
        v.setSpacing(8)
        titre = QLabel("Finesse", cadre)
        titre.setObjectName("carte_titre")
        v.addWidget(titre)
        ligne = QHBoxLayout()
        self._groupe = QButtonGroup(self)
        self.boutons_finesse = {}
        for niveau in plans.NIVEAUX:
            bouton = QPushButton(plans.libelle_niveau(niveau), cadre)
            bouton.setObjectName("finesse_bouton")
            bouton.setCheckable(True)
            bouton.setChecked(niveau == self._niveau)
            bouton.clicked.connect(lambda _=False, n=niveau: self._choisir(n))
            self._groupe.addButton(bouton)
            ligne.addWidget(bouton)
            self.boutons_finesse[niveau] = bouton
        ligne.addStretch(1)
        v.addLayout(ligne)
        # Mode expert : « nombre de points » et « seuil texte » éditables (priment sur le niveau).
        self.bloc_expert = QWidget(cadre)
        exp = QHBoxLayout(self.bloc_expert)
        exp.setContentsMargins(0, 0, 0, 0)
        exp.addWidget(QLabel("Nombre de points", self.bloc_expert))
        self.champ_points = QLineEdit(self.bloc_expert)
        exp.addWidget(self.champ_points)
        exp.addWidget(QLabel("Seuil texte (px)", self.bloc_expert))
        self.champ_seuil = QLineEdit(self.bloc_expert)
        exp.addWidget(self.champ_seuil)
        v.addWidget(self.bloc_expert)
        self.bloc_expert.setVisible(reglages.lire_mode_expert())
        self._remplir_expert()
        return cadre

    def _choisir(self, niveau) -> None:
        self._niveau = niveau
        for n, b in self.boutons_finesse.items():
            b.setChecked(n == niveau)
        self._remplir_expert()

    def _remplir_expert(self) -> None:
        p = plans.finesse_params(self._niveau)
        self.champ_points.setText(str(p["max_samples"]))
        self.champ_seuil.setText(str(p["text_thresh_px"]))

    def _ajouter(self) -> None:
        fichiers, _ = QFileDialog.getOpenFileNames(
            self, "Ajouter des plans", "", "Plans (*.pdf *.tif *.tiff *.png *.jpg)")
        for chemin in fichiers:
            self.liste.addItem(chemin)

    # ── Paramètres et lancement ───────────────────────────────────────
    def params_courants(self) -> dict:
        """Paramètres de la finesse choisie ; en Mode expert, les champs éditables priment."""
        p = plans.finesse_params(self._niveau)
        if not self.bloc_expert.isHidden():   # Mode expert actif (robuste sans fenêtre affichée)
            p["max_samples"] = self._entier(self.champ_points.text(), p["max_samples"])
            p["text_thresh_px"] = self._entier(self.champ_seuil.text(), p["text_thresh_px"])
        return p

    @staticmethod
    def _entier(texte, defaut):
        try:
            return int(str(texte).strip())
        except (TypeError, ValueError):
            return defaut

    def travaux(self) -> list:
        travaux = []
        for i in range(self.liste.count()):
            chemin = Path(self.liste.item(i).text())
            travaux.append((chemin, chemin.parent))
        return travaux

    def _lancer(self) -> None:
        travaux = self.travaux()
        if travaux:
            self.lancer_demande.emit(travaux, self.params_courants())
