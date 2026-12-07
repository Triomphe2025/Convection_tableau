"""Écran Types de documents (phase 2E, d'après docs/maquettes/06_types).

Gauche : la liste des types par famille (registre de types_documents). Droite : le détail du type
choisi (reconnaissance, colonnes et largeurs, champs du pied, sorties, lecture par défaut, écran
d'attente, relecture) et les actions Tester sur un fichier (detecter_type et ses preuves),
Dupliquer, Modifier (ouvre l'éditeur). L'écran ne lit ni n'écrit aucun fichier client ; Dupliquer
passe par TemplateManager (modèles de l'utilisateur dans son dossier).
"""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

import types_documents as td
from trios_qt import presentation, theme

_SORTIE_LIBELLE = {"excel": "Excel", "dxf": "DXF"}
_PROFIL_LIBELLE = {"claude": "Précis (Claude)", "cad": "Rendu vectoriel", "tesseract": "Rapide",
                   "formatage": "Mise en forme", "log-replay": "Rejeu du journal"}
_ATTENTE_LIBELLE = {"tableau": "lecture en direct", "plan": "rendu du plan",
                    "excel": "mise en forme", "journal": "rejeu"}


class PageTypes(QWidget):
    """Écran Types ; charge le registre, affiche le détail, duplique ou renvoie vers l'éditeur."""

    retour_reglages = Signal()
    commencer_assistant = Signal()

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_types")
        self._jetons = jetons or theme.charger_jetons()
        self._nom_courant = None
        self.items_types = {}
        self._construire()
        self.recharger()

    # ── Construction ──────────────────────────────────────────────────
    def _construire(self) -> None:
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 20, 28, 20)
        colonne.setSpacing(12)
        colonne.addLayout(self._entete())
        corps = QHBoxLayout()
        corps.setSpacing(16)
        corps.addWidget(self._panneau_liste(), 0)
        corps.addWidget(self._panneau_detail(), 1)
        colonne.addLayout(corps, 1)
        colonne.addWidget(self._banniere_assistant())

    def _entete(self) -> QHBoxLayout:
        ligne = QHBoxLayout()
        bloc = QVBoxLayout()
        bloc.setSpacing(2)
        fil = QHBoxLayout()
        fil.setSpacing(4)
        self.lien_reglages = QPushButton("Réglages", self)
        self.lien_reglages.setObjectName("lien_modifier")
        self.lien_reglages.setFlat(True)
        self.lien_reglages.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lien_reglages.clicked.connect(self.retour_reglages.emit)
        fil.addWidget(self.lien_reglages, 0)
        fil.addWidget(QLabel("› Types de documents", self), 0)
        fil.addStretch(1)
        bloc.addLayout(fil)
        titre = QLabel("Types de documents", self)
        titre.setObjectName("titre_ecran")
        bloc.addWidget(titre)
        sous = QLabel("Un type dit à l'appli comment reconnaître un document, quoi en extraire "
                      "et quoi produire.", self)
        sous.setObjectName("sous_titre_ecran")
        sous.setWordWrap(True)
        bloc.addWidget(sous)
        ligne.addLayout(bloc, 1)
        self.bouton_nouveau = QPushButton("Nouveau type", self)
        self.bouton_nouveau.setObjectName("action_principale")
        self.bouton_nouveau.clicked.connect(lambda: self.nouveau())
        ligne.addWidget(self.bouton_nouveau, 0, Qt.AlignmentFlag.AlignTop)
        return ligne

    def _panneau_liste(self) -> QWidget:
        zone = QScrollArea(self)
        zone.setObjectName("types_liste")
        zone.setWidgetResizable(True)
        zone.setFixedWidth(300)
        zone.setFrameShape(QFrame.Shape.NoFrame)
        self._contenu_liste = QWidget()
        self._contenu_liste.setObjectName("types_liste_contenu")   # fond sombre (viewport)
        self._liste_layout = QVBoxLayout(self._contenu_liste)
        self._liste_layout.setContentsMargins(2, 4, 8, 10)    # titre non rogné, pas de blanc
        self._liste_layout.setSpacing(6)
        zone.setWidget(self._contenu_liste)
        return zone

    def _panneau_detail(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(22, 18, 22, 18)
        v.setSpacing(12)
        haut = QHBoxLayout()
        bloc = QVBoxLayout()
        bloc.setSpacing(2)
        self.detail_tag = QLabel("", cadre)
        self.detail_tag.setObjectName("type_tag")
        bloc.addWidget(self.detail_tag)
        self.detail_titre = QLabel("", cadre)
        self.detail_titre.setObjectName("type_titre")
        bloc.addWidget(self.detail_titre)
        haut.addLayout(bloc, 1)
        self.bouton_tester = QPushButton("Tester sur un fichier", cadre)
        self.bouton_tester.setObjectName("action_secondaire")
        self.bouton_tester.clicked.connect(lambda: self.tester_fichier())
        haut.addWidget(self.bouton_tester, 0, Qt.AlignmentFlag.AlignTop)
        self.bouton_dupliquer = QPushButton("Dupliquer", cadre)
        self.bouton_dupliquer.setObjectName("action_secondaire")
        self.bouton_dupliquer.clicked.connect(lambda: self.dupliquer())
        haut.addWidget(self.bouton_dupliquer, 0, Qt.AlignmentFlag.AlignTop)
        self.bouton_modifier = QPushButton("Modifier", cadre)
        self.bouton_modifier.setObjectName("action_secondaire")
        self.bouton_modifier.clicked.connect(lambda: self.modifier_courant())
        haut.addWidget(self.bouton_modifier, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(haut)
        self._corps = QVBoxLayout()
        self._corps.setSpacing(12)
        v.addLayout(self._corps)
        self.detail_lecture = QLabel("", cadre)
        self.detail_lecture.setObjectName("temps_detail")
        self.detail_lecture.setWordWrap(True)
        v.addWidget(self.detail_lecture)
        self.etiquette_test = QLabel("", cadre)
        self.etiquette_test.setObjectName("etat_cle")
        self.etiquette_test.setWordWrap(True)
        v.addWidget(self.etiquette_test)
        v.addStretch(1)
        return cadre

    def _banniere_assistant(self) -> QWidget:
        # Squelette (vérifié par capture) : l'assistant « type depuis une page exemple » viendra.
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(20, 14, 20, 14)
        v.setSpacing(8)
        haut = QHBoxLayout()
        bloc = QVBoxLayout()
        bloc.setSpacing(1)
        titre = QLabel("Un nouveau document arrive ? Crée son type à partir d'une page exemple",
                       cadre)
        titre.setObjectName("carte_titre")
        bloc.addWidget(titre)
        sous = QLabel("Cinq étapes guidées, sans code. Le type rejoint ensuite la liste et la "
                      "reconnaissance automatique.", cadre)
        sous.setObjectName("temps_detail")
        sous.setWordWrap(True)
        bloc.addWidget(sous)
        haut.addLayout(bloc, 1)
        self.lien_commencer = QPushButton("Commencer", cadre)
        self.lien_commencer.setObjectName("lien_modifier")
        self.lien_commencer.setFlat(True)
        self.lien_commencer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.lien_commencer.clicked.connect(self.commencer_assistant.emit)
        haut.addWidget(self.lien_commencer, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(haut)
        etapes = QHBoxLayout()
        libelles = ("Déposer une page exemple", "Encadrer le tableau et ses colonnes",
                    "Nommer les champs du pied de page", "Tester sur trois pages",
                    "Enregistrer et partager")
        for i, libelle in enumerate(libelles, 1):
            case = QVBoxLayout()
            case.setSpacing(1)
            num = QLabel(str(i), cadre)
            num.setObjectName("type_tag")
            case.addWidget(num)
            texte = QLabel(libelle, cadre)
            texte.setObjectName("type_colonnes")
            texte.setWordWrap(True)
            case.addWidget(texte)
            etapes.addLayout(case, 1)
        v.addLayout(etapes)
        return cadre

    # ── Données ───────────────────────────────────────────────────────
    def recharger(self) -> None:
        from template import TemplateManager
        self._gestionnaire = TemplateManager()
        self._modeles = {m.name: m for m in self._gestionnaire.all()}
        self._registre = td.registre(self._modeles)
        self._remplir_liste()
        noms = [n for _, noms in presentation.groupes_types(self._registre) for n in noms]
        if noms:
            self.selectionner_type(self._nom_courant if self._nom_courant in noms else noms[0])

    def _remplir_liste(self) -> None:
        while self._liste_layout.count():
            el = self._liste_layout.takeAt(0)
            w = el.widget()
            if w is not None:
                w.deleteLater()
        self.items_types = {}
        for famille, noms in presentation.groupes_types(self._registre):
            couleur = presentation.couleur_famille(famille, self._jetons)
            entete = QLabel(f"●  {presentation.libelle_groupe(famille).upper()}",
                            self._contenu_liste)
            entete.setObjectName("groupe_entete")
            entete.setStyleSheet(f"color: {couleur};")   # couleur propre à la famille (maquette)
            self._liste_layout.addWidget(entete)
            for nom in noms:
                self._liste_layout.addWidget(self._item_type(nom))
        self._liste_layout.addStretch(1)

    def _item_type(self, nom) -> QWidget:
        type_ = self._registre[nom]
        carte = QFrame(self._contenu_liste)
        carte.setObjectName("type_item")
        carte.setProperty("actif", nom == self._nom_courant)
        v = QVBoxLayout(carte)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(1)
        titre = QLabel(nom, carte)
        titre.setObjectName("type_nom")
        v.addWidget(titre)
        sous = QLabel(self._sous_titre_item(type_), carte)
        sous.setObjectName("type_colonnes")
        v.addWidget(sous)
        carte.mousePressEvent = lambda _e, n=nom: self.selectionner_type(n)
        carte.setCursor(Qt.CursorShape.PointingHandCursor)
        self.items_types[nom] = carte
        return carte

    def _sous_titre_item(self, type_) -> str:
        if type_.reconnaissance.entete_colonnes:
            return " · ".join(type_.reconnaissance.entete_colonnes)
        return {"plan": "PDF ou TIFF grand format → DXF",
                "excel": "classeur Excel à mettre en forme",
                "journal": "refaire l'Excel sans appeler Claude"}.get(type_.famille, "")

    # ── Détail ────────────────────────────────────────────────────────
    def selectionner_type(self, nom) -> None:
        if nom not in self._registre:
            return
        self._nom_courant = nom
        for n, carte in self.items_types.items():
            carte.setProperty("actif", n == nom)
            carte.style().unpolish(carte)
            carte.style().polish(carte)
        self.etiquette_test.setText("")
        self._afficher_detail(self._registre[nom])

    def _afficher_detail(self, type_) -> None:
        self.detail_tag.setText(presentation.libelle_groupe(type_.famille))
        self.detail_titre.setText(type_.nom)
        tableau = type_.famille == "tableau"
        self.bouton_dupliquer.setEnabled(tableau)
        self.bouton_modifier.setEnabled(tableau)
        self._vider(self._corps)
        self.tags_colonnes, self.tags_pied = {}, {}
        boites = QHBoxLayout()
        boites.setSpacing(12)
        boites.addWidget(self._boite("Comment il est reconnu", "✓",
                                     self._lignes_reconnaissance(type_)), 1)
        sorties = [f"{_SORTIE_LIBELLE.get(s, s)}" for s in type_.sorties] or ["—"]
        boites.addWidget(self._boite("Ce qui est produit", "→", sorties), 1)
        self._corps.addLayout(boites)
        self._ligne_tags("Colonnes extraites (largeur Excel)",
                         self._paires_colonnes(type_), self.tags_colonnes)
        self._ligne_tags("Champs du pied de page",
                         [(c, "") for c in self._champs_pied(type_)], self.tags_pied)
        profil = _PROFIL_LIBELLE.get(type_.profil_lecture, type_.profil_lecture or "—")
        attente = _ATTENTE_LIBELLE.get(type_.ecran_attente, type_.ecran_attente or "—")
        relecture = "cellules douteuses" if type_.relecture else "non"
        self.detail_lecture.setText(
            f"Lecture par défaut : {profil}     Écran d'attente : {attente}"
            f"     Relecture : {relecture}")

    def _vider(self, layout) -> None:
        while layout.count():
            el = layout.takeAt(0)
            w = el.widget()
            if w is not None:
                w.setParent(None)        # retrait immédiat (deleteLater est différé)
                w.deleteLater()
            elif el.layout() is not None:
                self._vider(el.layout())

    def _boite(self, titre, puce, lignes) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("detail_boite")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(5)
        t = QLabel(titre, cadre)
        t.setObjectName("detail_boite_titre")
        v.addWidget(t)
        for ligne in lignes:
            puce_label = QLabel(f"{puce}  {ligne}", cadre)
            puce_label.setObjectName("detail_puce")
            puce_label.setWordWrap(True)
            v.addWidget(puce_label)
        v.addStretch(1)
        return cadre

    def _ligne_tags(self, titre, paires, cible) -> None:
        if not paires:
            return
        section = QLabel(titre, self)
        section.setObjectName("detail_section")
        self._corps.addWidget(section)
        flux = QHBoxLayout()
        flux.setSpacing(6)
        for nom, suffixe in paires:
            chip = QLabel(f"{nom}  {suffixe}" if suffixe else str(nom), self)
            chip.setObjectName("tag_colonne")
            flux.addWidget(chip, 0)
            cible[nom] = chip
        flux.addStretch(1)
        self._corps.addLayout(flux)

    def _lignes_reconnaissance(self, type_):
        r = type_.reconnaissance
        lignes = []
        if r.mots_pied:
            lignes.append("pied : " + ", ".join(r.mots_pied))
        if r.marque_cartouche:
            lignes.append(f"marque « {r.marque_cartouche} » dans le cartouche")
        if r.format_page:
            lignes.append(r.format_page)
        return lignes or ["par l'extension du fichier"]

    def _paires_colonnes(self, type_):
        cols = type_.reconnaissance.entete_colonnes
        modele = self._modeles.get(type_.nom)
        return [(col, int(modele.col_width(col)) if modele else 20) for col in cols]

    def _champs_pied(self, type_):
        modele = self._modeles.get(type_.nom)
        if not modele:
            return []
        return [c.get("key", "") for c in modele.footer_extract_fields if c.get("key")]

    # ── Actions ───────────────────────────────────────────────────────
    def tester_fichier(self, choisir_fn=None):
        """Teste detecter_type sur un fichier choisi ; affiche type, confiance et preuves."""
        chemin = (choisir_fn or self._choisir_fichier)()
        if not chemin:
            return None
        type_, confiance, preuves = td.detecter_type(chemin)
        nom = type_.nom if type_ is not None else "à préciser"
        self.etiquette_test.setText(
            f"Détecté : {nom} ({int(confiance * 100)} %) — " + " ; ".join(preuves or []))
        return type_, confiance, preuves

    def _choisir_fichier(self):
        chemin, _ = QFileDialog.getOpenFileName(self, "Tester sur un fichier")
        return chemin

    def dupliquer(self):
        """Duplique le modèle courant en « <nom> (copie) » (modèle utilisateur) ; rend le nom."""
        import copy
        if self._nom_courant not in self._modeles:
            return None
        base = self._modeles[self._nom_courant]
        nom = self._nom_libre(f"{base.name} (copie)")
        clone = copy.deepcopy(base)
        clone.name = nom
        self._gestionnaire.add_or_update(clone)
        self._nom_courant = nom
        self.recharger()
        return nom

    # ── Éditeur (Modifier / Nouveau type) ─────────────────────────────
    def preparer_editeur_modifier(self):
        """Éditeur pour le type courant : un modèle livré s'édite sous une copie (reste intact)."""
        import copy
        base = self._modeles.get(self._nom_courant)
        if base is None:
            return None
        modele = copy.deepcopy(base)
        if self._gestionnaire.est_livre(base.name):
            modele.name = self._nom_libre(f"{base.name} (copie)")
            origine = None
        else:
            origine = base.name
        return self._editeur(modele, origine)

    def preparer_editeur_nouveau(self):
        from template import TableTemplate
        modele = TableTemplate(name=self._nom_libre("Nouveau type"), columns=["COL1", "COL2"])
        return self._editeur(modele, None)

    def _editeur(self, modele, origine):
        from trios_qt.editeur_type import EditeurType
        editeur = EditeurType(modele, self._gestionnaire, nom_origine=origine,
                              jetons=self._jetons, parent=self)
        editeur.enregistre.connect(self._apres_edition)
        editeur.supprime.connect(self._apres_suppression)
        return editeur

    def modifier_courant(self, ouvrir_fn=None):
        editeur = self.preparer_editeur_modifier()
        if editeur is not None:
            (ouvrir_fn or (lambda e: e.exec()))(editeur)

    def nouveau(self, ouvrir_fn=None):
        (ouvrir_fn or (lambda e: e.exec()))(self.preparer_editeur_nouveau())

    def _apres_edition(self, nom) -> None:
        self._nom_courant = nom
        self.recharger()

    def _apres_suppression(self, _nom) -> None:
        self._nom_courant = None
        self.recharger()

    def _nom_libre(self, souhaite) -> str:
        noms = set(self._modeles)
        if souhaite not in noms:
            return souhaite
        i = 2
        while f"{souhaite} {i}" in noms:
            i += 1
        return f"{souhaite} {i}"
