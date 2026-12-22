"""Écran d'attente « Vectorisation en direct » (phase 2F, d'après 08_traitement_plan).

Piloté par les événements de ServicePlans (dict) : en-tête (plan courant + Mini-fenêtre / Arrêter),
stepper 5 étapes (Nettoyage, Textes et traits, Squelette, Vecteurs, Export DXF), vue du scan
(les entités tracées viennent en F4), panneau « Calques » (compteurs par calque, cumulés depuis les
paquets d'entités) et série de plans case par case. Aucun calcul ici : tout vient des événements.
"""
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGraphicsScene, QGraphicsView, QHBoxLayout, QLabel, QPushButton, QSlider,
    QVBoxLayout, QWidget,
)

from trios_qt import plans, theme


class PageAttentePlan(QWidget):
    """Écran d'attente d'une série de plans ; sur_evenement(e) le met à jour."""

    arret_demande = Signal()
    mini_demande = Signal()
    ouvrir_dxf = Signal(str)
    ouvrir_dossier = Signal(str)

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_attente_plan")
        self._jetons = jetons or theme.charger_jetons()
        self.etapes = {}                 # libellé affiché -> QLabel du stepper
        self.etape_active = None
        self.compteurs_calque = {}       # calque -> nombre d'entités (cumulé)
        self._plan_courant = None        # plan affiché (le compte de calques est le sien)
        self.etiquettes_calque = {}      # calque -> QLabel du compteur
        self.cartes_serie = {}           # nom de plan -> (carte, QLabel d'état)
        # Repère du scan affiché : les entités arrivent en mm (= pixels × scale) ; on les ramène
        # au repère pixel de l'image (÷ scale). y_vers_haut dit s'il faut retourner y (le pipeline
        # actuel ne retourne pas → False). Valeurs posées à plan_debut depuis l'événement.
        self._scale = 1.0
        self._h_px = 0
        self._y_vers_haut = False
        self._dernier_dxf = None         # dernier DXF écrit (boutons de fin)
        self._dossier_folios = None      # nombre de folios du dossier produit (écran de fin)
        self._a_dossier = False          # un dossier a été assemblé (pas une vectorisation seule)
        self._arret_demande = False
        self._apercus = []               # couches d'aperçu (image nettoyée, textes, squelette)
        self._chrono = {}                # étape affichée -> secondes cumulées
        self._chrono_debut = {}          # étape affichée -> début de la passe en cours
        self._chrono_actif = None        # étape affichée en cours (ou None)
        self._minuteur = QTimer(self)    # rafraîchit le temps de l'étape en cours (1 s)
        self._minuteur.setInterval(1000)
        self._minuteur.timeout.connect(self._tic_chrono)
        self._construire()

    # ── Construction ──────────────────────────────────────────────────
    def _construire(self) -> None:
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 20, 28, 20)
        colonne.setSpacing(14)
        colonne.addLayout(self._entete())
        # Résumé de fin : « Dossier écrit : <nom>.dxf · N folios » (caché jusqu'à la fin).
        self.resume_fin = QLabel("", self)
        self.resume_fin.setObjectName("resume_fin_dossier")
        self.resume_fin.hide()
        colonne.addWidget(self.resume_fin)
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
        # Pastilles d'information (ce que fait l'écran, comme 08_a).
        self.pastilles_info = []
        for texte in ("Plan scanné · vectorisation", "Sur ce PC · gratuit", "→ DXF AutoCAD"):
            pastille = QLabel(texte, self)
            pastille.setObjectName("pastille_info")
            ligne.addWidget(pastille, 0)
            self.pastilles_info.append(pastille)
        ligne.addStretch(1)
        self.bouton_mini = QPushButton("Mini-fenêtre", self)
        self.bouton_mini.setObjectName("action_secondaire")
        self.bouton_mini.clicked.connect(self.mini_demande.emit)
        ligne.addWidget(self.bouton_mini, 0)
        self.bouton_arreter = QPushButton("Arrêter", self)
        self.bouton_arreter.setObjectName("bouton_arreter")
        self.bouton_arreter.clicked.connect(self._demander_arret)
        ligne.addWidget(self.bouton_arreter, 0)
        # Boutons de fin (cachés jusqu'à « fini ») : ouvrir le DXF ou son dossier.
        self.bouton_ouvrir_dxf = QPushButton("Ouvrir le DXF", self)
        self.bouton_ouvrir_dxf.setObjectName("action_principale")
        self.bouton_ouvrir_dxf.setVisible(False)
        self.bouton_ouvrir_dxf.clicked.connect(
            lambda: self._dernier_dxf and self.ouvrir_dxf.emit(self._dernier_dxf))
        ligne.addWidget(self.bouton_ouvrir_dxf, 0)
        self.bouton_ouvrir_dossier = QPushButton("Dossier", self)
        self.bouton_ouvrir_dossier.setObjectName("action_secondaire")
        self.bouton_ouvrir_dossier.setVisible(False)
        self.bouton_ouvrir_dossier.clicked.connect(
            lambda: self._dernier_dxf and self.ouvrir_dossier.emit(self._dernier_dxf))
        ligne.addWidget(self.bouton_ouvrir_dossier, 0)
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
        # Tout le scan tient dans la vue : pas de barres de défilement (on cadre, pas de scroll).
        self.vue.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.vue.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Badge « DXF écrit » posé sur la vue, révélé à la fin (sur_evenement « fini »).
        self.badge_dxf = QLabel("✓ DXF écrit", self.vue)
        self.badge_dxf.setObjectName("badge_dxf_vue")
        self.badge_dxf.move(12, 12)
        self.badge_dxf.hide()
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
        self._reinitialiser_fin()        # réutilisation : ni « arrêt demandé » ni boutons de fin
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
            haut = QHBoxLayout()
            icone = QLabel("🗺", carte)
            icone.setObjectName("icone_plan")
            haut.addWidget(icone, 0)
            titre = QLabel(nom, carte)
            titre.setObjectName("type_nom")
            haut.addWidget(titre, 1)
            cv.addLayout(haut)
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
        elif type_ == "apercu":
            self._apercu(e)
        elif type_ == "entites":
            self._entites(e["paquet"])
        elif type_ == "plan_fini":
            self._dernier_dxf = e.get("dxf") or self._dernier_dxf
            self._marquer_serie(e["nom"], "✓ DXF écrit")
        elif type_ == "dossier_fini":
            self._dernier_dxf = e.get("dxf") or self._dernier_dxf   # « Ouvrir le DXF »
            self._a_dossier = True
            self._dossier_folios = e.get("folios")
        elif type_ == "fini":
            self._etat_fin(arrete=False)
        elif type_ == "arrete":
            self._etat_fin(arrete=True)

    def _plan_debut(self, e) -> None:
        self.titre.setText(e["nom"])
        self._plan_courant = e["nom"]
        self.badge.setText("En cours")
        self.compteurs_calque = {}
        self._rafraichir_calques()
        self.scene.clear()                 # scène vide (tracé + scan du plan précédent effacés)
        self._items_vecteurs = []
        self._apercus = []
        self._scan_item = None
        self._reinitialiser_chrono()
        # Repère du scan de ce plan (mm = pixels × scale, y vers le bas par défaut).
        self._scale = float(e.get("scale") or 1.0) or 1.0
        self._h_px = int(e.get("scan_h_px") or 0)
        self._y_vers_haut = bool(e.get("y_vers_haut", False))
        if e.get("scan"):                  # image rendue au bon DPI (TIF natif ou page PDF)
            self.definir_scan(e["scan"])
            self._cadrer()                 # tout le scan visible dès le début (pas un bout zoomé)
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
            self._chrono_debut[libelle] = time.monotonic()
            self._chrono_actif = libelle
            if not self._minuteur.isActive():
                self._minuteur.start()
        else:
            self._cumuler_chrono(libelle)
            if self._chrono_actif == libelle:
                self._chrono_actif = None
        etiquette.setProperty("etat", "active" if active else "fait")
        etiquette.setText(self._texte_etape(libelle))
        self._repolir(etiquette)

    def _entites(self, paquet) -> None:
        for calque, points in paquet:
            self.compteurs_calque[calque] = self.compteurs_calque.get(calque, 0) + 1
            self._tracer(points)
        self._rafraichir_calques()
        self._cadrer()

    def _cadrer(self) -> None:
        # Toujours montrer tout le dessin : scan dès qu'il est posé, puis scan + tracé.
        rect = self.scene.itemsBoundingRect()
        if not rect.isEmpty():
            self.vue.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._cadrer()

    def _point_scene(self, x_mm, y_mm):
        # mm → pixel du scan : x/scale ; y/scale (ou h_px − y/scale si le repère a y vers le haut)
        px = x_mm / self._scale
        py = (self._h_px - y_mm / self._scale) if self._y_vers_haut else (y_mm / self._scale)
        return px, py

    def _tracer(self, points) -> None:
        if len(points) < 2:
            return
        chemin = QPainterPath()
        chemin.moveTo(*self._point_scene(*points[0]))
        for x, y in points[1:]:
            chemin.lineTo(*self._point_scene(x, y))
        item = self.scene.addPath(chemin, QPen(QColor(self._jetons["couleurs"]["rose_trios"]), 0))
        item.setZValue(1)
        self._items_vecteurs.append(item)

    def _apercu(self, e) -> None:
        # Couche d'aperçu d'une étape (image nettoyée, zones de texte, squelette) : PNG déjà
        # teinté, posé entre le scan et le tracé, mis à l'échelle du scan affiché.
        chemin = e.get("image")
        if not chemin:
            return
        pixmap = QPixmap(str(chemin))
        if pixmap.isNull():
            return
        item = self.scene.addPixmap(pixmap)
        item.setZValue(0)                  # scan (-1) < aperçus (0) < tracé (1)
        if self._scan_item is not None and pixmap.width() and pixmap.height():
            cible = self._scan_item.boundingRect()
            item.setScale(min(cible.width() / pixmap.width(),
                              cible.height() / pixmap.height()))
        self._apercus.append(item)
        self._cadrer()

    def definir_scan(self, chemin) -> None:
        """Pose l'image du scan derrière le tracé, en négatif (opacité réglée par le curseur)."""
        image = QImage(str(chemin))
        if image.isNull():
            return
        image.invertPixels()              # papier blanc → fond sombre, traits clairs (cf. 08_a)
        pixmap = QPixmap.fromImage(image)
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
        self.total_entites.setText(
            plans.etiquette_calques(self._plan_courant, sum(self.compteurs_calque.values())))

    def _marquer_serie(self, nom, texte) -> None:
        if nom in self.cartes_serie:
            self.cartes_serie[nom][1].setText(texte)

    # ── Chronomètre par étape ─────────────────────────────────────────
    def _reinitialiser_chrono(self) -> None:
        self._chrono = {}
        self._chrono_debut = {}
        self._chrono_actif = None
        self._minuteur.stop()
        for libelle, etiquette in self.etapes.items():
            etiquette.setText(libelle)

    def _cumuler_chrono(self, libelle) -> None:
        debut = self._chrono_debut.pop(libelle, None)
        if debut is not None:
            self._chrono[libelle] = self._chrono.get(libelle, 0.0) + (time.monotonic() - debut)

    def _tic_chrono(self) -> None:
        libelle = self._chrono_actif
        if libelle and libelle in self.etapes:
            self.etapes[libelle].setText(self._texte_etape(libelle))

    def _texte_etape(self, libelle) -> str:
        secondes = self._chrono.get(libelle, 0.0)
        debut = self._chrono_debut.get(libelle)
        if debut is not None:              # étape en cours : temps figé + passe courante
            secondes += time.monotonic() - debut
        return f"{libelle} · {self._fmt(secondes)}" if secondes >= 1 else libelle

    @staticmethod
    def _fmt(secondes) -> str:
        total = int(secondes)
        return f"{total // 60}:{total % 60:02d}"

    # ── Arrêt (le pipeline n'est pas interruptible au milieu d'un plan) ─
    def _demander_arret(self) -> None:
        # On ne coupe pas un plan en cours : on l'annonce et on attend la fin du plan courant.
        self._arret_demande = True
        self.bouton_arreter.setText("Arrêt après ce plan")
        self.bouton_arreter.setEnabled(False)
        self.badge.setText("Arrêt demandé…")
        self.arret_demande.emit()

    def _etat_fin(self, arrete) -> None:
        if self._chrono_actif:             # fige le temps de l'étape encore en cours
            self._cumuler_chrono(self._chrono_actif)
            self._chrono_actif = None
        self._minuteur.stop()
        self.badge.setText("Arrêté" if arrete else "Terminé")
        self.etape_courante.setText("")
        if not arrete:
            self.badge_dxf.show()          # « DXF écrit » seulement si la série va au bout
        if not arrete and self._a_dossier and self._dernier_dxf:
            from pathlib import Path
            self.resume_fin.setText(
                plans.texte_fin_dossier(Path(self._dernier_dxf).name, self._dossier_folios))
            self.resume_fin.show()
        if self._dernier_dxf:
            self.bouton_ouvrir_dxf.setVisible(True)
            self.bouton_ouvrir_dossier.setVisible(True)
        self.bouton_arreter.setVisible(False)

    def _reinitialiser_fin(self) -> None:
        self._arret_demande = False
        self._dernier_dxf = None
        self._dossier_folios = None
        self._a_dossier = False
        self.resume_fin.clear()
        self.resume_fin.hide()
        self.bouton_arreter.setText("Arrêter")
        self.bouton_arreter.setEnabled(True)
        self.bouton_arreter.setVisible(True)
        self.bouton_ouvrir_dxf.setVisible(False)
        self.bouton_ouvrir_dossier.setVisible(False)
        self.badge_dxf.hide()

    def _repolir(self, widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
