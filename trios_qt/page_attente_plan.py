"""Écran d'attente « Vectorisation en direct » (phase 2F, d'après 08_traitement_plan).

Piloté par les événements de ServicePlans (dict) : en-tête (plan courant + Mini-fenêtre / Arrêter),
stepper 5 étapes (Nettoyage, Textes et traits, Squelette, Vecteurs, Export DXF), vue du scan
(les entités tracées viennent en F4), panneau « Calques » (compteurs par calque, cumulés depuis les
paquets d'entités) et série de plans case par case. Aucun calcul ici : tout vient des événements.
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from trios_qt import plans, theme


class PageAttentePlan(QWidget):
    """Écran d'attente d'une série de plans ; sur_evenement(e) le met à jour."""

    arret_demande = Signal()
    mini_demande = Signal()

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_attente_plan")
        self._jetons = jetons or theme.charger_jetons()
        self.etapes = {}                 # libellé affiché -> QLabel du stepper
        self.etape_active = None
        self.compteurs_calque = {}       # calque -> nombre d'entités (cumulé)
        self.etiquettes_calque = {}      # calque -> QLabel du compteur
        self.cartes_serie = {}           # nom de plan -> (carte, QLabel d'état)
        self._construire()

    # ── Construction ──────────────────────────────────────────────────
    def _construire(self) -> None:
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 20, 28, 20)
        colonne.setSpacing(14)
        colonne.addLayout(self._entete())
        colonne.addWidget(self._stepper())
        centre = QHBoxLayout()
        centre.setSpacing(16)
        centre.addWidget(self._carte_vue(), 2)
        centre.addWidget(self._carte_calques(), 1)
        colonne.addLayout(centre, 1)
        colonne.addWidget(self._carte_serie())

    def _entete(self) -> QHBoxLayout:
        ligne = QHBoxLayout()
        self.titre = QLabel("", self)
        self.titre.setObjectName("traitement_fichier")
        ligne.addWidget(self.titre, 0)
        self.badge = QLabel("En cours", self)
        self.badge.setObjectName("pastille_encours")
        ligne.addWidget(self.badge, 0)
        ligne.addStretch(1)
        self.bouton_mini = QPushButton("Mini-fenêtre", self)
        self.bouton_mini.setObjectName("action_secondaire")
        self.bouton_mini.clicked.connect(self.mini_demande.emit)
        ligne.addWidget(self.bouton_mini, 0)
        self.bouton_arreter = QPushButton("Arrêter", self)
        self.bouton_arreter.setObjectName("bouton_arreter")
        self.bouton_arreter.clicked.connect(self.arret_demande.emit)
        ligne.addWidget(self.bouton_arreter, 0)
        return ligne

    def _stepper(self) -> QWidget:
        cadre = QWidget(self)
        ligne = QHBoxLayout(cadre)
        ligne.setContentsMargins(0, 0, 0, 0)
        ligne.setSpacing(10)
        for libelle in plans.ETAPES_AFFICHEES:
            etiquette = QLabel(libelle, cadre)
            etiquette.setObjectName("etape_plan")
            etiquette.setProperty("etat", "attente")
            ligne.addWidget(etiquette, 1)
            self.etapes[libelle] = etiquette
        return cadre

    def _carte_vue(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(16, 14, 16, 14)
        haut = QHBoxLayout()
        titre = QLabel("Vectorisation en direct", cadre)
        titre.setObjectName("carte_titre")
        haut.addWidget(titre, 1)
        self.etape_courante = QLabel("", cadre)
        self.etape_courante.setObjectName("temps_detail")
        haut.addWidget(self.etape_courante, 0)
        v.addLayout(haut)
        self.scene = QGraphicsScene(cadre)
        self.vue = QGraphicsView(self.scene, cadre)
        self.vue.setObjectName("lecture_vue")
        v.addWidget(self.vue, 1)
        # Superposition DXF / scan : le curseur règle l'opacité du scan derrière le tracé.
        bas = QHBoxLayout()
        bas.addWidget(QLabel("Scan", cadre), 0)
        self.curseur_opacite = QSlider(Qt.Orientation.Horizontal, cadre)
        self.curseur_opacite.setRange(0, 100)
        self.curseur_opacite.setValue(40)
        self.curseur_opacite.valueChanged.connect(self._opacite_scan)
        bas.addWidget(self.curseur_opacite, 1)
        v.addLayout(bas)
        self._scan_item = None
        self._items_vecteurs = []
        return cadre

    def _carte_calques(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(6)
        haut = QHBoxLayout()
        titre = QLabel("Calques", cadre)
        titre.setObjectName("carte_titre")
        haut.addWidget(titre, 1)
        self.total_entites = QLabel("0 entités", cadre)
        self.total_entites.setObjectName("temps_detail")
        haut.addWidget(self.total_entites, 0)
        v.addLayout(haut)
        self._calques_boite = QVBoxLayout()
        self._calques_boite.setSpacing(4)
        v.addLayout(self._calques_boite)
        note = QLabel("Chaque calque devient un calque AutoCAD. Les textes restent éditables.",
                      cadre)
        note.setObjectName("temps_detail")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        return cadre

    def _carte_serie(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(18, 12, 18, 12)
        self.titre_serie = QLabel("Plans de la série", cadre)
        self.titre_serie.setObjectName("carte_titre")
        v.addWidget(self.titre_serie)
        self._serie_ligne = QHBoxLayout()
        self._serie_ligne.setSpacing(8)
        v.addLayout(self._serie_ligne)
        return cadre

    # ── Série ─────────────────────────────────────────────────────────
    def definir_serie(self, noms) -> None:
        while self._serie_ligne.count():
            w = self._serie_ligne.takeAt(0).widget()
            if w is not None:
                w.setParent(None)                # retrait immédiat (deleteLater est différé)
                w.deleteLater()
        self.cartes_serie = {}
        for nom in noms:
            carte = QFrame(self)
            carte.setObjectName("carte_plan")
            cv = QVBoxLayout(carte)
            cv.setContentsMargins(10, 8, 10, 8)
            cv.setSpacing(1)
            titre = QLabel(nom, carte)
            titre.setObjectName("type_nom")
            cv.addWidget(titre)
            etat = QLabel("en attente", carte)
            etat.setObjectName("type_colonnes")
            cv.addWidget(etat)
            self._serie_ligne.addWidget(carte, 1)
            self.cartes_serie[nom] = (carte, etat)
        self.titre_serie.setText(f"Plans de la série · {len(noms)} plan(s)")

    # ── Événements ────────────────────────────────────────────────────
    def sur_evenement(self, e) -> None:
        type_ = e.get("type")
        if type_ == "plan_debut":
            self._plan_debut(e)
        elif type_ == "etape":
            self._etape(e["nom"], active=True)
        elif type_ == "etape_finie":
            self._etape(e["nom"], active=False)
        elif type_ == "entites":
            self._entites(e["paquet"])
        elif type_ == "plan_fini":
            self._marquer_serie(e["nom"], "✓ DXF écrit")
        elif type_ == "arrete":
            self.badge.setText("Arrêté")

    def _plan_debut(self, e) -> None:
        self.titre.setText(e["nom"])
        self.badge.setText("En cours")
        self.compteurs_calque = {}
        self._rafraichir_calques()
        self.scene.clear()                 # scène vide (tracé + scan du plan précédent effacés)
        self._items_vecteurs = []
        self._scan_item = None
        if e.get("scan"):                  # QPixmap lit TIF/PNG/JPG ; un PDF reste None (ignoré)
            self.definir_scan(e["scan"])
        for etiquette in self.etapes.values():
            etiquette.setProperty("etat", "attente")
            self._repolir(etiquette)
        self._marquer_serie(e["nom"], "en cours")

    def _etape(self, libelle, active) -> None:
        etiquette = self.etapes.get(libelle)
        if etiquette is None:
            return
        if active:
            self.etape_active = libelle
            self.etape_courante.setText(libelle)
        etiquette.setProperty("etat", "active" if active else "fait")
        self._repolir(etiquette)

    def _entites(self, paquet) -> None:
        for calque, points in paquet:
            self.compteurs_calque[calque] = self.compteurs_calque.get(calque, 0) + 1
            self._tracer(points)
        self._rafraichir_calques()
        if self._items_vecteurs:
            self.vue.fitInView(self.scene.itemsBoundingRect(),
                               Qt.AspectRatioMode.KeepAspectRatio)

    def _tracer(self, points) -> None:
        if len(points) < 2:
            return
        chemin = QPainterPath()
        x0, y0 = points[0]
        chemin.moveTo(x0, -y0)               # y vers le haut en DXF → inversé pour la scène
        for x, y in points[1:]:
            chemin.lineTo(x, -y)
        item = self.scene.addPath(chemin, QPen(QColor(self._jetons["couleurs"]["rose_trios"]), 0))
        item.setZValue(1)
        self._items_vecteurs.append(item)

    def definir_scan(self, chemin) -> None:
        """Pose l'image du scan derrière le tracé (opacité réglée par le curseur)."""
        pixmap = QPixmap(str(chemin))
        if pixmap.isNull():
            return
        if self._scan_item is not None:
            self.scene.removeItem(self._scan_item)
        self._scan_item = self.scene.addPixmap(pixmap)
        self._scan_item.setZValue(-1)
        self._opacite_scan(self.curseur_opacite.value())

    def _opacite_scan(self, valeur) -> None:
        if self._scan_item is not None:
            self._scan_item.setOpacity(max(0.0, min(1.0, valeur / 100.0)))

    def _rafraichir_calques(self) -> None:
        while self._calques_boite.count():
            w = self._calques_boite.takeAt(0).widget()
            if w is not None:
                w.setParent(None)                # retrait immédiat (deleteLater est différé)
                w.deleteLater()
        self.etiquettes_calque = {}
        for calque in sorted(self.compteurs_calque):
            ligne = QHBoxLayout()
            nom = QLabel(calque, self)
            nom.setObjectName("temps_detail")
            ligne.addWidget(nom, 1)
            compte = QLabel(str(self.compteurs_calque[calque]), self)
            compte.setObjectName("type_nom")
            ligne.addWidget(compte, 0)
            cadre = QWidget(self)
            cadre.setLayout(ligne)
            self._calques_boite.addWidget(cadre)
            self.etiquettes_calque[calque] = compte
        self.total_entites.setText(f"{sum(self.compteurs_calque.values())} entités")

    def _marquer_serie(self, nom, texte) -> None:
        if nom in self.cartes_serie:
            self.cartes_serie[nom][1].setText(texte)

    def _repolir(self, widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
