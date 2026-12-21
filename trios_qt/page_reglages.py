"""Écran Réglages (phase 2E, d'après docs/maquettes/05_reglages).

Cartes : Lecture (profil par défaut, mode lot par défaut, relire même en cache, cache + Vider),
Clé API (masquée, Afficher, Tester), Types de documents (aperçu + liens vers l'écran Types),
Lexique (ajouter / consulter), Mode expert (moteurs expérimentaux + interface classique).

Chaque réglage agit vraiment : il est persisté par trios_qt/reglages.py (pas de second stockage)
et relu par l'écran Convertir (profil / lot) ou le service (relire en cache). Le test de clé passe
par trios_qt/verif_cle (appel minimal, 0 jeton) dans un fil ; la clé n'est jamais journalisée.
"""
from PySide6.QtCore import Qt, QThreadPool, QRunnable, QObject, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

import interface_helpers
from trios_qt import presentation, reglages, theme, verif_cle

_STATUT_COULEUR = {verif_cle.VALIDE: "succes", verif_cle.REFUSEE: "erreur",
                   verif_cle.RESEAU: "a_relire", verif_cle.VIDE: "texte_discret"}


class _SignalCle(QObject):
    fini = Signal(str, str)


class _TacheCle(QRunnable):
    """Teste la clé dans un fil (l'appel réseau ne gèle pas l'écran)."""

    def __init__(self, cle, fabrique_client, signal):
        super().__init__()
        self._cle = cle
        self._fabrique = fabrique_client
        self._signal = signal

    def run(self):
        statut, message = verif_cle.tester_cle(self._cle, fabrique_client=self._fabrique)
        self._signal.fini.emit(statut, message)


class PageReglages(QWidget):
    """Écran Réglages ; lit et écrit les réglages persistés, sans logique de conversion."""

    gerer_types = Signal()
    modifier_type = Signal(str)
    ajouter_lexique = Signal()
    consulter_lexique = Signal()
    cle_changee = Signal()

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_reglages")
        self._jetons = jetons or theme.charger_jetons()
        self._signal_cle = _SignalCle()
        self._signal_cle.fini.connect(self._afficher_resultat_cle)
        self._construire()
        self._charger_valeurs()

    # ── Construction ──────────────────────────────────────────────────
    def _construire(self) -> None:
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 24, 28, 20)
        colonne.setSpacing(16)
        titre = QLabel("Réglages", self)
        titre.setObjectName("titre_ecran")
        colonne.addWidget(titre)
        sous = QLabel("Valeurs par défaut des nouvelles conversions. "
                      "Chaque conversion peut encore les changer.", self)
        sous.setObjectName("sous_titre_ecran")
        sous.setWordWrap(True)
        colonne.addWidget(sous)

        grille = QGridLayout()
        grille.setSpacing(16)
        grille.addWidget(self._carte_lecture(), 0, 0)
        grille.addWidget(self._carte_cle(), 0, 1)
        grille.addWidget(self._carte_types(), 1, 0)
        grille.addWidget(self._carte_lexique(), 1, 1)
        grille.setColumnStretch(0, 1)
        grille.setColumnStretch(1, 1)
        colonne.addLayout(grille)
        colonne.addWidget(self._carte_plans())
        colonne.addWidget(self._carte_expert())
        colonne.addStretch(1)

    def _carte_plans(self) -> QWidget:
        cadre, v = self._carte("Plans")
        v.addWidget(QLabel("Gabarit des dossiers (DXF)", cadre))
        ligne = QHBoxLayout()
        self.champ_gabarit = QLineEdit(cadre)
        self.champ_gabarit.setText(reglages.lire_gabarit())
        self.champ_gabarit.setPlaceholderText("Choisis un gabarit DXF…")
        self.champ_gabarit.editingFinished.connect(
            lambda: reglages.ecrire_gabarit(self.champ_gabarit.text()))
        ligne.addWidget(self.champ_gabarit, 1)
        bouton = QPushButton("Parcourir…", cadre)
        bouton.setObjectName("action_secondaire")
        bouton.clicked.connect(self._choisir_gabarit)
        ligne.addWidget(bouton, 0)
        v.addLayout(ligne)
        v.addWidget(self._sous_texte("Modèle de cartouche et de présentations du dossier de "
                                     "plans ; gardé dans tes réglages.", cadre))
        return cadre

    def _choisir_gabarit(self) -> None:
        chemin, _ = QFileDialog.getOpenFileName(self, "Choisir le gabarit", "",
                                                "Gabarit DXF (*.dxf)")
        if chemin:
            self.champ_gabarit.setText(chemin)
            reglages.ecrire_gabarit(chemin)

    def _carte(self, titre) -> tuple:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(10)
        if titre:
            etiquette = QLabel(titre, cadre)
            etiquette.setObjectName("carte_titre")
            v.addWidget(etiquette)
        return cadre, v

    def _carte_lecture(self) -> QWidget:
        cadre, v = self._carte("Lecture")
        v.addWidget(QLabel("Profil par défaut", cadre))
        self.combo_profil = QComboBox(cadre)
        for profil in presentation.PROFILS_TABLEAU:
            self.combo_profil.addItem(f"{profil.titre} — {profil.moteur}", profil.cle)
        self.combo_profil.currentIndexChanged.connect(self._sur_profil)
        v.addWidget(self.combo_profil)

        self.bascule_lot = QCheckBox("Mode économique (lot) par défaut", cadre)
        self.bascule_lot.setObjectName("interrupteur")
        self.bascule_lot.toggled.connect(reglages.ecrire_mode_lot_defaut)
        v.addWidget(self.bascule_lot)
        v.addWidget(self._sous_texte("50 % moins cher, résultat différé.", cadre))
        self.bascule_relire = QCheckBox("Relire même les pages déjà lues", cadre)
        self.bascule_relire.setObjectName("interrupteur")
        self.bascule_relire.toggled.connect(reglages.ecrire_relire_cache)
        v.addWidget(self.bascule_relire)
        v.addWidget(self._sous_texte("Ignore le cache. Utile après un changement de modèle.",
                                     cadre))

        ligne = QHBoxLayout()
        bloc = QVBoxLayout()
        bloc.setSpacing(2)
        bloc.addWidget(QLabel("Cache des lectures", cadre))
        detail = QLabel("Relance et reprise sans relire ni repayer.", cadre)
        detail.setObjectName("temps_detail")
        bloc.addWidget(detail)
        ligne.addLayout(bloc, 1)
        self.bouton_vider = QPushButton("Vider", cadre)
        self.bouton_vider.setObjectName("action_secondaire")
        self.bouton_vider.clicked.connect(self.vider_cache)
        ligne.addWidget(self.bouton_vider, 0, Qt.AlignmentFlag.AlignTop)
        v.addLayout(ligne)
        v.addStretch(1)
        return cadre

    def _sous_texte(self, texte, parent) -> QLabel:
        # Sous-texte gris sous un interrupteur (indenté sous le libellé), comme 05_reglages.
        label = QLabel(texte, parent)
        label.setObjectName("temps_detail")
        label.setContentsMargins(44, 0, 0, 0)
        return label

    def _carte_cle(self) -> QWidget:
        cadre, v = self._carte("Clé API Anthropic")
        v.addWidget(QLabel("Clé", cadre))
        ligne = QHBoxLayout()
        self.champ_cle = QLineEdit(cadre)
        self.champ_cle.setEchoMode(QLineEdit.EchoMode.Password)
        self.champ_cle.setPlaceholderText("sk-ant-…")
        self.champ_cle.editingFinished.connect(self._sur_cle_saisie)
        ligne.addWidget(self.champ_cle, 1)
        self.bouton_oeil = QPushButton("👁", cadre)
        self.bouton_oeil.setObjectName("bouton_oeil")
        self.bouton_oeil.setToolTip("Afficher la clé")
        self.bouton_oeil.setCheckable(True)
        self.bouton_oeil.toggled.connect(self._basculer_oeil)
        ligne.addWidget(self.bouton_oeil, 0)
        self.bouton_tester = QPushButton("Tester", cadre)
        self.bouton_tester.setObjectName("action_secondaire")
        self.bouton_tester.clicked.connect(lambda: self.evaluer_cle())
        ligne.addWidget(self.bouton_tester, 0)
        v.addLayout(ligne)
        self.etiquette_cle = QLabel("", cadre)
        self.etiquette_cle.setObjectName("etat_cle")
        v.addWidget(self.etiquette_cle)
        lien = QLabel('<a href="https://console.anthropic.com" '
                      f'style="color:{self._jetons["couleurs"]["rose_trios"]};'
                      'text-decoration:none;">Obtenir ou gérer une clé '
                      'sur console.anthropic.com</a>', cadre)
        lien.setObjectName("lien_console")
        lien.setOpenExternalLinks(True)
        v.addWidget(lien)
        v.addStretch(1)
        return cadre

    def _carte_types(self) -> QWidget:
        cadre, v = self._carte(None)
        entete = QHBoxLayout()
        titre = QLabel("Types de documents", cadre)
        titre.setObjectName("carte_titre")
        entete.addWidget(titre, 1)
        self.bouton_gerer_types = QPushButton("Gérer les types", cadre)
        self.bouton_gerer_types.setObjectName("action_secondaire")
        self.bouton_gerer_types.clicked.connect(self.gerer_types.emit)
        entete.addWidget(self.bouton_gerer_types, 0)
        v.addLayout(entete)
        self.liens_modifier = {}
        from template import TemplateManager
        for modele in list(TemplateManager().all())[:3]:
            v.addWidget(self._ligne_type(cadre, modele))
        v.addStretch(1)
        return cadre

    def _ligne_type(self, parent, modele) -> QWidget:
        bloc = QWidget(parent)
        ligne = QHBoxLayout(bloc)
        ligne.setContentsMargins(0, 0, 0, 0)
        gauche = QVBoxLayout()
        gauche.setSpacing(1)
        nom = QLabel(modele.name, bloc)
        nom.setObjectName("type_nom")
        gauche.addWidget(nom)
        cols = QLabel(" · ".join(modele.columns), bloc)
        cols.setObjectName("type_colonnes")
        gauche.addWidget(cols)
        ligne.addLayout(gauche, 1)
        lien = QPushButton("Modifier", bloc)
        lien.setObjectName("lien_modifier")
        lien.setFlat(True)
        lien.setCursor(Qt.CursorShape.PointingHandCursor)
        lien.clicked.connect(lambda _=False, n=modele.name: self.modifier_type.emit(n))
        self.liens_modifier[modele.name] = lien
        ligne.addWidget(lien, 0, Qt.AlignmentFlag.AlignTop)
        return bloc

    def _carte_lexique(self) -> QWidget:
        cadre, v = self._carte("Lexique")
        detail = QLabel("Les valeurs validées aident à corriger les lectures suivantes.", cadre)
        detail.setObjectName("temps_detail")
        detail.setWordWrap(True)
        v.addWidget(detail)
        ligne = QHBoxLayout()
        ajouter = QPushButton("Ajouter un Excel corrigé…", cadre)
        ajouter.setObjectName("action_secondaire")
        ajouter.clicked.connect(self.ajouter_lexique.emit)
        ligne.addWidget(ajouter)
        consulter = QPushButton("Consulter / modifier", cadre)
        consulter.setObjectName("action_secondaire")
        consulter.clicked.connect(self.consulter_lexique.emit)
        ligne.addWidget(consulter)
        v.addLayout(ligne)
        v.addStretch(1)
        return cadre

    def _carte_expert(self) -> QWidget:
        cadre, v = self._carte(None)
        ligne = QHBoxLayout()
        self.bascule_expert = QCheckBox("Mode expert", cadre)
        self.bascule_expert.setObjectName("interrupteur")
        self.bascule_expert.toggled.connect(self._sur_expert)
        ligne.addWidget(self.bascule_expert, 0)
        detail = QLabel("Affiche les moteurs expérimentaux et les outils de diagnostic. "
                        "Rien d'autre ne change.", cadre)
        detail.setObjectName("temps_detail")
        detail.setWordWrap(True)
        ligne.addWidget(detail, 1)
        self.bouton_classique = QPushButton("Ouvrir l'interface classique", cadre)
        self.bouton_classique.setObjectName("action_secondaire")
        self.bouton_classique.clicked.connect(self.ouvrir_interface_classique)
        ligne.addWidget(self.bouton_classique, 0)
        v.addLayout(ligne)
        return cadre

    # ── Valeurs persistées ────────────────────────────────────────────
    def _charger_valeurs(self) -> None:
        from config import Config
        index = self.combo_profil.findData(reglages.lire_profil_defaut())
        self.combo_profil.setCurrentIndex(index if index >= 0 else 0)
        self.bascule_lot.setChecked(reglages.lire_mode_lot_defaut())
        self.bascule_relire.setChecked(reglages.lire_relire_cache())
        self.bascule_expert.setChecked(reglages.lire_mode_expert())
        self.bouton_classique.setVisible(reglages.lire_mode_expert())
        cle = reglages.lire_cle_api() or getattr(Config, "CLAUDE_API_KEY", "")
        self.champ_cle.setText(cle)
        if cle.strip():
            self._poser_statut("texte_discret", "Clé enregistrée sur ce PC uniquement")
        else:
            self._poser_statut("a_relire", "Clé absente")

    def _poser_statut(self, cle_couleur, texte) -> None:
        couleur = self._jetons["couleurs"][cle_couleur]
        self.etiquette_cle.setStyleSheet(f"color: {couleur};")
        self.etiquette_cle.setText(texte)

    def _sur_profil(self, _index) -> None:
        reglages.ecrire_profil_defaut(self.combo_profil.currentData())

    def _sur_expert(self, actif) -> None:
        reglages.ecrire_mode_expert(actif)
        self.bouton_classique.setVisible(actif)

    def _basculer_oeil(self, affiche) -> None:
        self.champ_cle.setEchoMode(
            QLineEdit.EchoMode.Normal if affiche else QLineEdit.EchoMode.Password)
        self.bouton_oeil.setToolTip("Masquer la clé" if affiche else "Afficher la clé")

    def _sur_cle_saisie(self) -> None:
        from config import Config
        cle = self.champ_cle.text().strip()
        reglages.ecrire_cle_api(cle)
        Config.CLAUDE_API_KEY = cle
        self.cle_changee.emit()

    # ── Clé API ───────────────────────────────────────────────────────
    def evaluer_cle(self, fabrique_client=None) -> None:
        """Teste la clé. Sans fabrique : dans un fil (production). Avec : synchrone (tests)."""
        cle = self.champ_cle.text().strip()
        if fabrique_client is not None:
            statut, message = verif_cle.tester_cle(cle, fabrique_client=fabrique_client)
            self._afficher_resultat_cle(statut, message)
            return
        self.etiquette_cle.setText("Test en cours…")
        QThreadPool.globalInstance().start(_TacheCle(cle, None, self._signal_cle))

    def _afficher_resultat_cle(self, statut, message) -> None:
        from config import Config
        if statut == verif_cle.VALIDE:
            cle = self.champ_cle.text().strip()
            reglages.ecrire_cle_api(cle)
            Config.CLAUDE_API_KEY = cle
            self.cle_changee.emit()
            message = "Clé valide · enregistrée sur ce PC uniquement"
        self._poser_statut(_STATUT_COULEUR.get(statut, "texte_discret"), message)

    # ── Cache ─────────────────────────────────────────────────────────
    def vider_cache(self, confirmer=None, vider_fn=None) -> bool:
        """Vide le cache après confirmation. confirmer/vider_fn injectables (tests)."""
        if confirmer is None:
            def confirmer():
                reponse = QMessageBox.question(
                    self, "Vider le cache",
                    "Vider le cache des lectures ? Les prochaines conversions reliront tout.")
                return reponse == QMessageBox.StandardButton.Yes
        if not confirmer():
            return False
        (vider_fn or _vider_caches_reels)()
        return True

    def ouvrir_interface_classique(self) -> None:
        from trios_qt import interface_classique

        def prevenir(message):
            QMessageBox.information(self, "Interface classique", message)
        interface_classique.ouvrir(prevenir=prevenir)

    def etat_cle_courante(self) -> str:
        from config import Config
        return interface_helpers.etat_cle_api(getattr(Config, "CLAUDE_API_KEY", ""))


def _vider_caches_reels() -> None:
    import cache_claude
    import cache_lectures
    cache_claude.purger(0, 0)
    cache_lectures.purger(0, 0)
