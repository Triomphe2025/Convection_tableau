"""Écran Relecture (phase 2D, d'après docs/maquettes/04_relecture).

Parcourt les points de `<nom>_points.json` (via relecture_modele.Relecture) : liste à gauche avec
leur état, au centre l'extrait du scan zoomé sur la cellule (cadre orange) et la ligne de
comparaison (cadre bleu pointillé), la ligne en champs modifiables, l'explication et la confiance,
puis Garder / Remplacer / Passer et « Enregistrer dans l'Excel ». L'image de page est fournie par
un rappel `image_de_page(page)` (la fenêtre la cherche dans le dossier de travail ou la régénère) :
si elle manque, un message clair, jamais un écran vide. L'état est persisté par le modèle.
"""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPen, QPixmap
from PySide6.QtWidgets import (
    QFrame, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar,
    QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from trios_qt import icones, theme

_LIBELLE_ETAT = {"a_voir": "À voir", "garde": "Gardé", "corrige": "Corrigé", "passe": "Passé"}


def _abreger(valeur, maxi=20):
    """Valeur raccourcie à maxi caractères avec « … » (la complète va en infobulle)."""
    v = str(valeur)
    return v if len(v) <= maxi else v[:maxi] + "…"


class PageRelecture(QWidget):
    """Relecture des points d'un document ; definir_relecture(...) la charge."""

    enregistre = Signal(bool)        # True = enregistré, False = classeur verrouillé
    points_changes = Signal()        # pour le compteur de la barre latérale
    ouvrir_demande = Signal()        # écran vide : « Ouvrir un document à relire »

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_relecture")
        self._jetons = jetons or theme.charger_jetons()
        self._relecture = None
        self._image_de_page = lambda page: None
        self._retenir_lexique = lambda *a: None   # (colonne, valeur_lue, valeur_retenue)
        self._points = []
        self._affichees = {}          # valeurs affichées à l'ouverture du point (ligne de base)
        self._courant = -1
        self._taille_image = (1, 1)
        self._zoom = 1.5
        self._construire()

    def _construire(self) -> None:
        from PySide6.QtWidgets import QStackedWidget
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 22, 28, 18)
        colonne.setSpacing(12)
        colonne.addWidget(self._entete())
        self._contenu = QWidget(self)
        centre = QHBoxLayout(self._contenu)
        centre.setContentsMargins(0, 0, 0, 0)
        centre.setSpacing(16)
        centre.addWidget(self._liste(), 0)
        centre.addWidget(self._carte_centre(), 1)
        self._vide = self._construire_vide()
        self._pile_centre = QStackedWidget(self)
        self._pile_centre.addWidget(self._vide)
        self._pile_centre.addWidget(self._contenu)
        colonne.addWidget(self._pile_centre, 1)
        self._pile_centre.setCurrentWidget(self._vide)   # écran vide tant qu'aucun document

    def _construire_vide(self) -> QWidget:
        w = QWidget(self)
        v = QVBoxLayout(w)
        v.addStretch(1)
        hint = QLabel("Aucun document en relecture.", w)
        hint.setObjectName("temps_detail")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(hint)
        self.bouton_ouvrir = QPushButton("Ouvrir un document à relire", w)
        self.bouton_ouvrir.setObjectName("bouton_lancer")
        self.bouton_ouvrir.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bouton_ouvrir.clicked.connect(self.ouvrir_demande.emit)
        rang = QHBoxLayout()
        rang.addStretch(1)
        rang.addWidget(self.bouton_ouvrir)
        rang.addStretch(1)
        v.addLayout(rang)
        v.addStretch(1)
        return w

    def _entete(self) -> QWidget:
        cadre = QWidget(self)
        v = QVBoxLayout(cadre)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        ligne = QHBoxLayout()
        self.titre = QLabel("Relecture", cadre)
        self.titre.setObjectName("titre_ecran")
        # Le titre ne doit pas élargir la fenêtre quand le nom du document est long : il peut
        # rétrécir (texte élidé + nom complet en infobulle, posés dans definir_relecture).
        self.titre.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        ligne.addWidget(self.titre, 1)
        self.bouton_enregistrer = QPushButton("Enregistrer dans l'Excel", cadre)
        self.bouton_enregistrer.setObjectName("action_secondaire")
        self.bouton_enregistrer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bouton_enregistrer.clicked.connect(self.enregistrer)
        ligne.addWidget(self.bouton_enregistrer, 0)
        v.addLayout(ligne)
        bas = QHBoxLayout()
        self.barre = QProgressBar(cadre)
        self.barre.setObjectName("relecture_barre")
        self.barre.setTextVisible(False)
        self.barre.setFixedHeight(4)
        self.etiquette_progres = QLabel("0 sur 0 traités", cadre)
        self.etiquette_progres.setObjectName("temps_detail")
        bas.addWidget(self.barre, 1)
        bas.addWidget(self.etiquette_progres, 0)
        v.addLayout(bas)
        return cadre

    def _liste(self) -> QWidget:
        self.liste = QListWidget(self)
        self.liste.setObjectName("relecture_liste")
        self.liste.setFixedWidth(260)
        self.liste.setWordWrap(True)          # texte non tronqué (retour à la ligne, cf. maquette)
        self.liste.currentRowChanged.connect(self._sur_selection)
        return self.liste

    def _pastille(self):
        # Pastille orange (comme la maquette), à gauche de chaque point.
        from PySide6.QtCore import Qt as _Qt
        from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPixmap
        pm = QPixmap(14, 14)
        pm.fill(_Qt.GlobalColor.transparent)
        pe = QPainter(pm)
        pe.setRenderHint(QPainter.RenderHint.Antialiasing)
        pe.setBrush(QBrush(QColor(self._jetons["couleurs"]["a_relire"])))
        pe.setPen(_Qt.PenStyle.NoPen)
        pe.drawEllipse(2, 2, 10, 10)
        pe.end()
        return QIcon(pm)

    def _carte_centre(self) -> QFrame:
        carte = QFrame(self)
        carte.setObjectName("carte_lecture")
        v = QVBoxLayout(carte)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(10)
        entete = QHBoxLayout()
        self.titre_point = QLabel("", carte)
        self.titre_point.setObjectName("lecture_titre")
        self.sous_point = QLabel("", carte)
        self.sous_point.setObjectName("temps_detail")
        bloc = QVBoxLayout()
        bloc.setSpacing(1)
        bloc.addWidget(self.titre_point)
        bloc.addWidget(self.sous_point)
        entete.addLayout(bloc, 1)
        self.bouton_moins = QPushButton("−", carte)
        self.bouton_moins.setObjectName("mini_icone")
        self.bouton_moins.setFixedSize(28, 24)
        self.bouton_moins.clicked.connect(lambda: self._zoomer(-0.25))
        self.etiquette_zoom = QLabel("150 %", carte)
        self.bouton_plus = QPushButton("+", carte)
        self.bouton_plus.setObjectName("mini_icone")
        self.bouton_plus.setFixedSize(28, 24)
        self.bouton_plus.clicked.connect(lambda: self._zoomer(0.25))
        entete.addWidget(self.bouton_moins, 0)
        entete.addWidget(self.etiquette_zoom, 0)
        entete.addWidget(self.bouton_plus, 0)
        v.addLayout(entete)

        c = self._jetons["couleurs"]
        self._scene = QGraphicsScene(self)
        self.vue = QGraphicsView(self._scene, carte)
        self.vue.setObjectName("lecture_vue")
        self.vue.setFixedHeight(180)
        self._pixmap_item = QGraphicsPixmapItem()
        self._scene.addItem(self._pixmap_item)
        # Miniature de la page entière, à gauche, avec la zone marquée (comme la maquette).
        self._mini_scene = QGraphicsScene(self)
        self.miniature = QGraphicsView(self._mini_scene, carte)
        self.miniature.setObjectName("lecture_mini")
        self.miniature.setFixedSize(84, 180)
        self._mini_item = QGraphicsPixmapItem()
        self._mini_scene.addItem(self._mini_item)
        rangee_img = QHBoxLayout()
        rangee_img.setSpacing(10)
        rangee_img.addWidget(self.miniature, 0)
        rangee_img.addWidget(self.vue, 1)
        v.addLayout(rangee_img)

        self.message_image = QLabel("", carte)
        self.message_image.setObjectName("temps_detail")
        self.message_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message_image.setVisible(False)
        v.addWidget(self.message_image)

        self.legende = QLabel(carte)
        self.legende.setObjectName("temps_detail")
        self.legende.setText(
            f'<span style="color:{c["a_relire"]}">▢</span> cellule douteuse &nbsp;&nbsp; '
            f'<span style="color:{c["texte_natif"]}">┄</span> ligne de comparaison')
        v.addWidget(self.legende)

        self._champs_boite = QHBoxLayout()
        self._champs_boite.setSpacing(10)
        v.addLayout(self._champs_boite)
        self._champs = {}

        rangee_expl = QHBoxLayout()
        rangee_expl.setSpacing(8)
        icone_expl = QLabel(carte)
        icone_expl.setPixmap(icones.charger_icone("info", c["a_relire"], 16).pixmap(16, 16))
        icone_expl.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.explication = QLabel("", carte)
        self.explication.setObjectName("relecture_explication")
        self.explication.setWordWrap(True)
        rangee_expl.addWidget(icone_expl, 0)
        rangee_expl.addWidget(self.explication, 1)
        v.addLayout(rangee_expl)

        actions = QHBoxLayout()
        self.bouton_garder = QPushButton("Garder", carte)
        self.bouton_garder.setObjectName("bouton_lancer")
        self.bouton_garder.clicked.connect(self.garder)
        self.bouton_remplacer = QPushButton("Remplacer par la suggestion", carte)
        self.bouton_remplacer.setObjectName("action_secondaire")
        self.bouton_remplacer.clicked.connect(self.remplacer)
        self.bouton_passer = QPushButton("Passer", carte)
        self.bouton_passer.setObjectName("action_secondaire")
        self.bouton_passer.clicked.connect(self.passer)
        actions.addWidget(self.bouton_garder, 0)
        actions.addWidget(self.bouton_remplacer, 0)
        actions.addWidget(self.bouton_passer, 0)
        actions.addStretch(1)
        from PySide6.QtWidgets import QCheckBox
        self.case_lexique = QCheckBox("Retenir dans le lexique", carte)
        self.case_lexique.setObjectName("case_lot")
        actions.addWidget(self.case_lexique, 0)
        v.addLayout(actions)

        aide = QLabel("Entrée garder · R remplacer · Tab cellule suivante · "
                      "Ctrl+↓ point suivant · Échap passer", carte)
        aide.setObjectName("temps_detail")
        aide.setWordWrap(True)   # passe à la ligne au lieu de forcer la largeur de la fenêtre
        v.addWidget(aide)
        v.addStretch(1)
        return carte

    # ── Chargement ───────────────────────────────────────────────────
    def definir_relecture(self, relecture, image_de_page=None, retenir_lexique=None) -> None:
        self._relecture = relecture
        if image_de_page is not None:
            self._image_de_page = image_de_page
        if retenir_lexique is not None:
            self._retenir_lexique = retenir_lexique
        self._pile_centre.setCurrentWidget(self._contenu)   # on quitte l'écran vide
        doc = relecture.enveloppe.get('document', '')
        self.titre.setText(f"Relecture · {_abreger(doc, 40)}" if doc else "Relecture")
        self.titre.setToolTip(f"Relecture · {doc}" if doc else "")
        # Seuls les points de cellule sont relus ici (les points de page n'ont pas de cellule).
        self._points = [p for p in relecture.points() if p.get("cellule_excel")]
        self.liste.clear()
        for p in self._points:
            item = QListWidgetItem(self._libelle_point(p))
            item.setIcon(self._pastille())
            self.liste.addItem(item)
        self._maj_progres()
        if self._points:
            self.liste.setCurrentRow(0)

    def _libelle_point(self, p) -> str:
        page = p.get("page_imprimee") or p.get("page")
        return (f"Page {page} · {p.get('bornier') or ''}\n"
                f"{p.get('cellule_excel')} · {p.get('colonne') or ''}\n"
                f"{_LIBELLE_ETAT.get(p.get('etat'), p.get('etat'))}")

    # ── Sélection d'un point ─────────────────────────────────────────
    def _sur_selection(self, rang: int) -> None:
        if not 0 <= rang < len(self._points):
            return
        self._courant = rang
        p = self._points[rang]
        page = p.get("page_imprimee") or p.get("page")
        self.titre_point.setText(f"Page {page} · bornier {p.get('bornier') or ''}")
        self.sous_point.setText(p.get("raison") or "")
        conf = p.get("confiance")
        expl = p.get("raison") or ""
        if conf is not None:
            expl = f"{expl}  ·  Confiance de lecture : {conf} %"
        self.explication.setText(expl)
        self._remplir_champs(p)
        self._charger_extrait(p)
        self._maj_boutons(p)

    def _maj_boutons(self, p) -> None:
        # Libellés avec la valeur (comme la maquette) ; « Remplacer » seulement s'il y a une
        # suggestion (sinon bouton caché et touche R sans effet).
        valeur = "" if p.get("valeur") is None else str(p["valeur"])
        self.bouton_garder.setText(f"Garder « {_abreger(valeur)} »  Entrée")
        self.bouton_garder.setToolTip(f"Garder « {valeur} »  Entrée")
        suggestion = p.get("suggestion")
        self.bouton_remplacer.setVisible(bool(suggestion))
        if suggestion:
            self.bouton_remplacer.setText(f"Remplacer par « {_abreger(suggestion)} »  R")
            self.bouton_remplacer.setToolTip(f"Remplacer par « {suggestion} »  R")

    def _remplir_champs(self, p) -> None:
        while self._champs_boite.count():
            el = self._champs_boite.takeAt(0)
            w = el.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._champs = {}
        self._affichees = {}
        # Ligne entière lue dans l'Excel (contexte) ; repli sur la seule cellule douteuse.
        colonnes, valeurs = self._relecture.ligne_du_point(p) if self._relecture else ([], [])
        if not colonnes:
            colonnes = [p.get("colonne") or ""]
            valeurs = [str(p.get("valeur") or "")]
        # Cellules d'autres points déjà décidés : montrer leur valeur retenue, pas l'ancienne.
        voisines = self._relecture.valeurs_retenues_voisines(p) if self._relecture else {}
        douteuse = p.get("colonne")
        for i, col in enumerate(colonnes):
            valeur = valeurs[i] if i < len(valeurs) else ""
            if col != douteuse and col in voisines:
                valeur = voisines[col]
            bloc = QVBoxLayout()
            lib = QLabel(str(col or ""), self)
            lib.setObjectName("champ_libelle")
            champ = QLineEdit(valeur, self)
            champ.setObjectName("champ_douteux" if col == douteuse else "champ_relecture")
            champ.setMinimumWidth(60)   # peut rétrécir : 40 car. n'élargissent pas l'écran
            bloc.addWidget(lib)
            bloc.addWidget(champ)
            self._champs[col] = champ
            self._affichees[col] = valeur
            cadre = QWidget(self)
            cadre.setLayout(bloc)
            self._champs_boite.addWidget(cadre)

    def _charger_extrait(self, p) -> None:
        self._scene.setForegroundBrush(QBrush(Qt.BrushStyle.NoBrush))
        for it in list(self._scene.items()):
            if isinstance(it, QGraphicsRectItem):
                self._scene.removeItem(it)
        chemin = self._image_de_page(p.get("page"))
        if chemin:
            self._afficher_image(chemin, p)
            return
        # Pas (encore) d'image : « chargement » si une source peut la produire, sinon message.
        self._pixmap_item.setPixmap(QPixmap())
        self.vue.setVisible(False)
        source = self._relecture.enveloppe.get("source") if self._relecture else None
        if source and p.get("page"):
            self.message_image.setText("Chargement de l'image…")
        elif not p.get("zone"):
            self.message_image.setText("Position de la cellule inconnue.")
        else:
            self.message_image.setText("Image de la page indisponible — relance la conversion "
                                       "ou ouvre l'Excel pour vérifier.")
        self.message_image.setVisible(True)

    def _afficher_image(self, chemin, p) -> None:
        self.vue.setVisible(True)
        self.message_image.setVisible(False)
        pixmap = QPixmap(str(chemin))
        self._pixmap_item.setPixmap(pixmap)
        self._taille_image = (pixmap.width() or 1, pixmap.height() or 1)
        c = self._jetons["couleurs"]
        zone = p.get("zone")
        if zone and zone.get("boite"):
            self._cadre(self._scene, zone["boite"], c["a_relire"], pointille=False)
        comp = p.get("zone_comparaison")
        if comp and comp.get("boite"):
            self._cadre(self._scene, comp["boite"], c["texte_natif"], pointille=True)
        self._remplir_miniature(pixmap, zone)
        self._cadrer_vue(p)

    def _remplir_miniature(self, pixmap, zone) -> None:
        for it in list(self._mini_scene.items()):
            if isinstance(it, QGraphicsRectItem):
                self._mini_scene.removeItem(it)
        self._mini_item.setPixmap(pixmap)
        if zone and zone.get("boite"):
            self._cadre(self._mini_scene, zone["boite"], self._jetons["couleurs"]["a_relire"],
                        pointille=False)
        if not self._mini_item.pixmap().isNull():
            self.miniature.fitInView(self._mini_item, Qt.AspectRatioMode.KeepAspectRatio)

    def _cadrer_vue(self, p) -> None:
        # Extrait zoomé sur la cellule (≈ 8 lignes centrées) ; page entière sans zone connue.
        if self._pixmap_item.pixmap().isNull():
            return
        zone = p.get("zone")
        largeur, hauteur = self._taille_image
        if not (zone and zone.get("boite")):
            self.vue.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
            return
        _, y0, _, y1 = zone["boite"]
        demi = max(y1 - y0, 0.01) * 4          # ≈ 8 lignes autour de la cellule
        centre = (y0 + y1) / 2
        haut = max(0.0, centre - demi)
        bas = min(1.0, centre + demi)
        self.vue.fitInView(QRectF(0, haut * hauteur, largeur, (bas - haut) * hauteur),
                           Qt.AspectRatioMode.KeepAspectRatio)

    def image_prete(self, page, chemin) -> None:
        """Appelée (fil UI) quand une image régénérée est prête ; affichée si c'est le point vu."""
        p = self._point_courant()
        if p is not None and p.get("page") == page and chemin:
            for it in list(self._scene.items()):
                if isinstance(it, QGraphicsRectItem):
                    self._scene.removeItem(it)
            self._afficher_image(chemin, p)

    def _cadre(self, scene, boite01, couleur, pointille):
        largeur, hauteur = self._taille_image
        x0, y0, x1, y1 = boite01
        rect = QGraphicsRectItem(QRectF(x0 * largeur, y0 * hauteur,
                                        (x1 - x0) * largeur, (y1 - y0) * hauteur))
        stylo = QPen(QColor(couleur), 3)
        if pointille:
            stylo.setStyle(Qt.PenStyle.DashLine)
        rect.setPen(stylo)
        scene.addItem(rect)

    def resizeEvent(self, e):
        # fitInView dépend de la taille de la vue : on recadre quand elle est enfin connue.
        super().resizeEvent(e)
        p = self._point_courant()
        if p is not None and not self._pixmap_item.pixmap().isNull():
            self._cadrer_vue(p)
            if not self._mini_item.pixmap().isNull():
                self.miniature.fitInView(self._mini_item, Qt.AspectRatioMode.KeepAspectRatio)

    def _zoomer(self, delta: float) -> None:
        self._zoom = max(0.5, min(4.0, self._zoom + delta))
        self.etiquette_zoom.setText(f"{int(self._zoom * 100)} %")
        self.vue.resetTransform()
        self.vue.scale(self._zoom, self._zoom)

    # ── Décisions ────────────────────────────────────────────────────
    def _point_courant(self):
        if 0 <= self._courant < len(self._points):
            return self._points[self._courant]
        return None

    def _valeurs_tapees(self) -> dict:
        return {col: ch.text() for col, ch in self._champs.items()}

    def _modifiees(self) -> dict:
        # Seules les cellules que l'utilisateur a réellement changées depuis l'ouverture du point.
        return {c: t for c, t in self._valeurs_tapees().items() if t != self._affichees.get(c, t)}

    def garder(self) -> None:
        p = self._point_courant()
        if p and self._relecture:
            valeurs = self._modifiees()
            self._relecture.appliquer(p["id"], valeurs)
            self._retenir(p, valeurs.get(p.get("colonne"), p.get("valeur")))
            self._apres_decision()

    def remplacer(self) -> None:
        p = self._point_courant()
        if not (p and self._relecture and p.get("suggestion")):
            return   # pas de suggestion : « Remplacer » n'a pas d'effet
        valeurs = self._modifiees()
        valeurs[p.get("colonne")] = p["suggestion"]
        self._relecture.appliquer(p["id"], valeurs)
        self._retenir(p, p["suggestion"])
        self._apres_decision()

    def _retenir(self, p, valeur_retenue) -> None:
        # « Retenir dans le lexique » : la forme validée (gardée ou corrigée) pour la cohérence.
        if self.case_lexique.isChecked() and p.get("colonne"):
            self._retenir_lexique(p.get("colonne"), p.get("valeur"), valeur_retenue)

    def passer(self) -> None:
        p = self._point_courant()
        if p and self._relecture:
            self._relecture.passer(p["id"])
            self._apres_decision()

    def _apres_decision(self) -> None:
        p = self._points[self._courant]
        item = self.liste.item(self._courant)
        if item is not None:
            item.setText(self._libelle_point(p))
        self._maj_progres()
        self.points_changes.emit()
        if self._courant + 1 < len(self._points):
            self.liste.setCurrentRow(self._courant + 1)

    def _maj_progres(self) -> None:
        if not self._relecture:
            return
        total = len(self._points)
        traites = sum(1 for p in self._points if p.get("etat") != "a_voir")
        self.barre.setMaximum(max(1, total))
        self.barre.setValue(traites)
        self.etiquette_progres.setText(f"{traites} sur {total} traités")

    def enregistrer(self) -> None:
        if not self._relecture:
            return
        import relecture_modele
        try:
            bilan = self._relecture.enregistrer_excel()
        except relecture_modele.VerrouError:
            self.message_image.setText("Le classeur est ouvert dans Excel : ferme-le puis "
                                       "réessaie. Ta relecture est conservée.")
            self.message_image.setVisible(True)
            self.enregistre.emit(False)
            return
        conflits = bilan.get("conflits") if isinstance(bilan, dict) else []
        if conflits:
            # Des cellules ne portaient plus leur valeur lue (Excel retouché) : rien écrit pour
            # elles, repassées « À voir » ; on le dit et on rafraîchit la liste.
            self._rafraichir_liste()
            self.message_image.setText(
                f"{len(conflits)} cellule(s) ont été modifiée(s) dans l'Excel depuis la lecture : "
                f"laissée(s) « À voir », rien n'a été écrit pour elles.")
            self.message_image.setVisible(True)
        self.points_changes.emit()
        self.enregistre.emit(True)

    def _rafraichir_liste(self) -> None:
        for i, p in enumerate(self._points):
            item = self.liste.item(i)
            if item is not None:
                item.setText(self._libelle_point(p))
        self._maj_progres()

    # ── Raccourcis clavier ───────────────────────────────────────────
    def keyPressEvent(self, e):
        from PySide6.QtCore import Qt as _Qt
        touche = e.key()
        if touche in (_Qt.Key.Key_Return, _Qt.Key.Key_Enter):
            self.garder()
        elif touche == _Qt.Key.Key_R:
            self.remplacer()
        elif touche == _Qt.Key.Key_Escape:
            self.passer()
        elif touche == _Qt.Key.Key_Down and e.modifiers() & _Qt.KeyboardModifier.ControlModifier:
            if self._courant + 1 < len(self._points):
                self.liste.setCurrentRow(self._courant + 1)
        else:
            super().keyPressEvent(e)
