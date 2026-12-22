"""Écran Plans → DXF (phase 2F) : file de plans + choix de finesse, lance la vectorisation.

Finesse en trois niveaux (Rapide / Standard / Précis) → paramètres internes (trios_qt.plans) ;
en Mode expert, « nombre de points » et « seuil texte » restent réglables (ils priment sur le
niveau). « Lancer » émet (travaux, params) ; la fenêtre démarre ServicePlans et montre l'écran
d'attente. Aucun calcul ici.
"""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from trios_qt import plans, reglages, theme
from trios_qt.carte_dossier import CarteDossier

# Formats de plan acceptés (sélection de fichiers ET glisser-déposer) ; une seule source.
FORMATS = (".pdf", ".tif", ".tiff", ".png", ".jpg", ".jpeg")
FILTRE_FICHIERS = "Plans (*.pdf *.tif *.tiff *.png *.jpg *.jpeg)"


class PagePlans(QWidget):
    """Accueil Plans → DXF ; lancer_demande(travaux, params) part vers l'écran d'attente."""

    lancer_demande = Signal(list, dict)

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_plans")
        self._jetons = jetons or theme.charger_jetons()
        self._niveau = "standard"
        self.setAcceptDrops(True)          # glisser-déposer de plans sur l'écran (R7)
        self._construire()
        self._maj_etat_vide()
        self._preremplir_dossier()

    def _preremplir_dossier(self) -> None:
        """Préremplit la carte « Dossier » avec les valeurs du dernier dossier produit."""
        dernier = reglages.lire_dernier_dossier()
        if dernier and Path(dernier).exists():
            from cad import dossier_plans as dp
            self.carte_dossier.remplir(dp.reprendre_dossier(dernier))

    def _construire(self) -> None:
        exterieur = QVBoxLayout(self)
        exterieur.setContentsMargins(0, 0, 0, 0)
        exterieur.setSpacing(0)
        # La page défile si la fenêtre est trop courte : les champs gardent leur hauteur normale.
        defilement = QScrollArea(self)
        defilement.setObjectName("plans_defilement")
        defilement.setWidgetResizable(True)
        defilement.setFrameShape(QFrame.Shape.NoFrame)
        contenu = QWidget()
        contenu.setObjectName("plans_contenu")
        colonne = QVBoxLayout(contenu)
        colonne.setContentsMargins(28, 24, 28, 20)
        colonne.setSpacing(14)
        titre = QLabel("Plans → DXF", contenu)
        titre.setObjectName("titre_ecran")
        colonne.addWidget(titre)
        sous = QLabel("Vectorise des plans scannés en DXF AutoCAD. Ajoute une série, choisis la "
                      "finesse, puis lance.", contenu)
        sous.setObjectName("sous_titre_ecran")
        sous.setWordWrap(True)
        colonne.addWidget(sous)

        # Zone de dépôt (état vide) ET liste (dès qu'un plan est ajouté) occupent la même place.
        self.zone_depot = self._zone_depot()
        colonne.addWidget(self.zone_depot)
        self.liste = QListWidget(contenu)
        self.liste.setObjectName("relecture_liste")
        # La liste prend la hauteur de son contenu (plus de grand vide avant « Ajouter… ») : elle
        # ne s'étire pas verticalement ; sa hauteur suit le nombre de plans (bornée).
        self.liste.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        colonne.addWidget(self.liste)
        ajouter = QPushButton("Ajouter des plans…", contenu)
        ajouter.setObjectName("action_secondaire")
        ajouter.clicked.connect(self._ajouter)
        colonne.addWidget(ajouter, 0, Qt.AlignmentFlag.AlignLeft)

        colonne.addWidget(self._carte_finesse())
        self.carte_dossier = CarteDossier(reglages.lire_gabarit(), 0, contenu)
        colonne.addWidget(self.carte_dossier)
        self.bouton_lancer = QPushButton("Lancer la vectorisation", contenu)
        self.bouton_lancer.setObjectName("action_principale")
        self.bouton_lancer.clicked.connect(self._lancer)
        colonne.addWidget(self.bouton_lancer, 0, Qt.AlignmentFlag.AlignLeft)
        colonne.addStretch(1)
        defilement.setWidget(contenu)
        exterieur.addWidget(defilement)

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
        # Moteur classique : ancien pipeline, seulement pour comparer la qualité.
        self.case_classique = QCheckBox("Moteur classique", self.bloc_expert)
        self.case_classique.setToolTip("Ancien moteur de plans — pour comparer la qualité")
        exp.addWidget(self.case_classique)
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

    def _zone_depot(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("zone_depot")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(24, 40, 24, 40)
        v.setSpacing(8)
        v.addStretch(1)
        titre = QLabel("Glisse des plans ici", cadre)
        titre.setObjectName("depot_invite")       # même style que la zone de dépôt de Convertir
        titre.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(titre)
        sous = QLabel("ou clique « Ajouter des plans… »", cadre)
        sous.setObjectName("sous_titre_ecran")
        sous.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(sous)
        formats = QLabel("Formats acceptés : PDF, TIF, TIFF, PNG, JPG", cadre)
        formats.setObjectName("depot_formats")
        formats.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(formats)
        v.addStretch(1)
        return cadre

    def _maj_etat_vide(self) -> None:
        # Liste vide → on montre la zone de dépôt ; sinon la liste des plans.
        vide = self.liste.count() == 0
        self.zone_depot.setVisible(vide)
        self.liste.setVisible(not vide)
        self._ajuster_hauteur_liste()

    def _ajuster_hauteur_liste(self) -> None:
        # Hauteur = contenu (bornée) : la liste ne garde plus un grand vide quand peu de plans.
        ligne = self.liste.sizeHintForRow(0) if self.liste.count() else 0
        if ligne <= 0:
            ligne = 22                               # repli : aucune ligne encore mesurable
        self.liste.setMaximumHeight(plans.hauteur_liste(self.liste.count(), ligne))

    def _ajouter(self) -> None:
        fichiers, _ = QFileDialog.getOpenFileNames(self, "Ajouter des plans", "", FILTRE_FICHIERS)
        self.ajouter_fichiers(fichiers)

    def ajouter_fichiers(self, chemins) -> None:
        """Ajoute les plans dont l'extension est acceptée (sélection ou glisser-déposer)."""
        for chemin in chemins:
            if Path(chemin).suffix.lower() in FORMATS:
                self.liste.addItem(str(chemin))
        self._maj_etat_vide()
        self.carte_dossier.definir_nb_plans(self.liste.count())   # un folio par plan

    # ── Glisser-déposer (R7) ──────────────────────────────────────────
    def dragEnterEvent(self, e) -> None:
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e) -> None:
        chemins = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        self.ajouter_fichiers(chemins)
        e.acceptProposedAction()

    # ── Paramètres et lancement ───────────────────────────────────────
    def params_courants(self) -> dict:
        """Paramètres de la finesse choisie ; en Mode expert, les champs éditables priment."""
        p = plans.finesse_params(self._niveau)
        if not self.bloc_expert.isHidden():   # Mode expert actif (robuste sans fenêtre affichée)
            p["max_samples"] = self._entier(self.champ_points.text(), p["max_samples"])
            p["text_thresh_px"] = self._entier(self.champ_seuil.text(), p["text_thresh_px"])
            if self.case_classique.isChecked():
                p["moteur"] = "classique"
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
