"""Fenêtre principale : barre latérale + QStackedWidget (une page vide par écran).

Structure de l'écran 01_convertir.png. Les pages sont vides à l'étape 3 (contenu aux étapes
suivantes) ; le changement d'écran se fait en fondu (jeton passage_ecran, 300 ms), sauf si les
animations sont réduites.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from trios_qt import animations, icones, theme


class _PontEvenements(QObject):
    """Fait traverser au fil de l'interface les événements émis par le fil de conversion."""
    recu = Signal(object)


class _SignauxImage(QObject):
    prete = Signal(int, str)


class _SignauxOutil(QObject):
    fini = Signal(str)


class _TacheOutil(QRunnable):
    """Exécute un outil « Ensuite » dans un fil ; rend son texte de résultat (ou l'erreur)."""

    def __init__(self, travail):
        super().__init__()
        self._travail = travail
        self.signaux = _SignauxOutil()

    def run(self):
        try:
            self.signaux.fini.emit(self._travail() or "")
        except Exception as exc:
            self.signaux.fini.emit(f"Échec de l'outil : {exc}")


class _TacheImage(QRunnable):
    """Régénère l'image d'une page du PDF dans un fil (sans figer l'interface)."""

    def __init__(self, source, page, dest):
        super().__init__()
        self._source, self._page, self._dest = source, page, dest
        self.signaux = _SignauxImage()

    def run(self):
        import relecture_modele as rm
        try:
            rm.regenerer_image_page(self._source, self._page, self._dest, zoom=2.0)
            self.signaux.prete.emit(self._page, str(self._dest))
        except Exception:
            pass   # image absente : l'écran garde son message « chargement »/indisponible


LARGEUR_BARRE = 232  # px, comme la maquette 01_convertir
TAILLE_ICONE = 18

TITRE_FENETRE = "TriosSeconverter"

# (clé, libellé, marque) ; marque : None, "compteur" (Relecture) ou "beta" (Plans → DXF).
NAV_PRINCIPALE = (
    ("convertir", "Convertir", None),
    ("relecture", "Relecture", "compteur"),
    ("mise_en_forme", "Mise en forme Excel", None),
    ("plans", "Plans → DXF", "beta"),
)
NAV_BAS = (
    ("reglages", "Réglages", None),
    ("aide", "Aide", None),
)


class FenetrePrincipale(QWidget):
    """Fenêtre racine ; expose .pages, .boutons et aller_a(clé) pour la navigation et les tests."""

    def __init__(self, jetons: dict | None = None, points_a_relire: int = 0,
                 fabrique_service=None, fabrique_service_plans=None):
        super().__init__()
        self._jetons = jetons or theme.charger_jetons()
        self._points_a_relire = points_a_relire
        self._fabrique_service = fabrique_service or self._fabrique_reelle
        self._fabrique_service_plans = fabrique_service_plans or self._fabrique_plans_reelle
        self._controleur = None
        self._ponts = []
        self._chemin_points_courant = None   # <nom>_points.json du dernier document converti
        self._relecture_courante = None
        self._excel_courant = None
        self._taches_image = []              # fils de régénération d'images (références gardées)
        self._avertissements = []            # QMessageBox non modaux (références gardées)
        self._dernier_avertissement = None   # (titre, texte) du dernier — repère de test
        self.setObjectName("fenetre")  # cible QSS du fond général (pas tous les QWidget)
        self.setWindowTitle(TITRE_FENETRE)
        self.resize(1360, 900)

        self.pages: dict[str, QWidget] = {}
        self.boutons: dict[str, QPushButton] = {}
        self._pile = QStackedWidget()
        self._groupe = QButtonGroup(self)
        self._groupe.setExclusive(True)
        self._duree = int(self._jetons["mouvement_ms"]["passage_ecran"])
        self._courbe = animations.courbe_depuis_jetons(self._jetons["courbe_standard"])

        racine = QHBoxLayout(self)
        racine.setContentsMargins(0, 0, 0, 0)
        racine.setSpacing(0)
        racine.addWidget(self._construire_barre_laterale())
        racine.addWidget(self._pile, 1)

        self._monter_convertir()
        self._monter_traitement()

        premiere = NAV_PRINCIPALE[0][0]
        self.boutons[premiere].setChecked(True)
        self._pile.setCurrentWidget(self.pages[premiere])

    def _monter_traitement(self) -> None:
        # Écrans de traitement hors barre latérale : atteints depuis « Lancer ». L'écran dépend
        # du fichier (mode économique → attente lot, sinon tableau), pas de Config.CLAUDE_MODE_LOT.
        from trios_qt.mini_fenetre import MiniFenetre
        from trios_qt.page_attente_lot import PageAttenteLot
        from trios_qt.page_traitement import PageTraitement
        self.page_traitement = PageTraitement()
        self.page_traitement.setProperty("classe", "page")
        self.pages["traitement"] = self.page_traitement
        self._pile.addWidget(self.page_traitement)
        self.page_attente_lot = PageAttenteLot()
        self.page_attente_lot.setProperty("classe", "page")
        self.pages["attente_lot"] = self.page_attente_lot
        self._pile.addWidget(self.page_attente_lot)

        from trios_qt.page_termine import PageTermine
        self.page_termine = PageTermine(self._jetons)
        self.page_termine.setProperty("classe", "page")
        self.pages["termine"] = self.page_termine
        self._pile.addWidget(self.page_termine)
        self._monter_relecture()
        self._monter_mise_en_forme()
        self._monter_plans()
        self._monter_attente_plan()
        self._monter_types()
        self._monter_reglages()

        self.page_convertir.lancer_demande.connect(self._lancer_conversion)
        for ecran in (self.page_traitement, self.page_attente_lot):
            ecran.arret_demande.connect(self._arreter_conversion)
            ecran.voir_resume.connect(self._voir_resume)
            ecran.mini_demande.connect(self._montrer_mini)
        self.page_attente_lot.relire_autre.connect(self._relire_courant)
        self.page_termine.relire_demande.connect(self._relire_courant)
        self.page_termine.ouvrir_excel.connect(self._ouvrir_excel)
        self.page_termine.ouvrir_dossier.connect(self._ouvrir_dossier)
        self.page_termine.outil_demande.connect(self._outil_demande)
        self.page_traitement.pause_demande.connect(self._pause_conversion)
        self.page_traitement.reprendre_demande.connect(self._reprendre_conversion)

        self.mini = MiniFenetre(parent=self)   # parentée : nettoyée avec la fenêtre (pas de fuite)
        self.mini.pause_demande.connect(self._pause_conversion)
        self.mini.reprendre_demande.connect(self._reprendre_conversion)
        self.mini.agrandir_demande.connect(self._agrandir_depuis_mini)
        self.tray = self._creer_tray()

    def _creer_tray(self):
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtWidgets import QSystemTrayIcon
        # Pas de zone de notification sous la plateforme offscreen (tests) : elle provoque une
        # violation d'accès native. On n'en crée une que sur un vrai bureau.
        if QGuiApplication.platformName() == "offscreen":
            return None
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return None
            tray = QSystemTrayIcon(self)
            tray.setToolTip(TITRE_FENETRE)
            tray.setVisible(True)
            return tray
        except Exception:
            return None

    def _ecran_pour(self, chemin):
        cle = "attente_lot" if self.page_convertir.est_differe_chemin(chemin) else "traitement"
        if cle == "traitement":
            # Titres de colonnes de la table de lecture depuis le modèle du fichier (retouche 6).
            self.page_traitement.lecture.definir_colonnes(
                self.page_convertir.colonnes_chemin(chemin))
        self.aller_a(cle)
        return self.pages[cle]

    def _lancer_conversion(self) -> None:
        from config import Config
        from trios_qt import reglages
        from trios_qt.lancement import ControleurLancement
        # Réglage « relire même les pages en cache » transmis au service via Config (lu par le
        # Converter et claude_ocr) : ignore le cache des lectures pour cette conversion.
        Config.CLAUDE_FORCER_RELECTURE = reglages.lire_relire_cache()
        couples = self.page_convertir.fichiers_a_lancer()
        if not couples:
            return
        self._controleur = ControleurLancement(self._fabrique_service, self._ecran_pour)
        self._controleur.lancer(couples)

    def _arreter_conversion(self) -> None:
        if self._controleur is not None:
            self._controleur.arreter()

    def _pause_conversion(self) -> None:
        if self._controleur is not None:
            self._controleur.pause()

    def _reprendre_conversion(self) -> None:
        if self._controleur is not None:
            self._controleur.reprendre()

    def _sur_evenement_fenetre(self, e) -> None:
        # Fin d'un document : retenir le chemin des points et rafraîchir le compteur de Relecture.
        import evenements as ev
        if e.type == ev.FIN and getattr(e, "points", None):
            self._chemin_points_courant = e.points
            self.maj_compteur_relecture()

    def _montrer_mini(self) -> None:
        # Bouton « Mini-fenêtre » : ouvre la mini (toujours au premier plan) et réduit la fenêtre.
        self.mini.show()
        self.mini.raise_()
        self.showMinimized()

    def _agrandir_depuis_mini(self) -> None:
        self.mini.hide()
        self.showNormal()
        self.activateWindow()

    def changeEvent(self, event):
        # Fenêtre réduite pendant une conversion : on montre la mini-fenêtre toujours visible.
        from PySide6.QtCore import QEvent
        if (event.type() == QEvent.Type.WindowStateChange
                and self.isMinimized()
                and self._controleur is not None and self._controleur.en_cours()):
            self.mini.show()
        super().changeEvent(event)

    def _fabrique_reelle(self, chemin, dossier, on_evenement):
        from pathlib import Path

        from converter import Converter
        from service_conversion import ServiceConversion

        pont = _PontEvenements()
        pont.recu.connect(on_evenement, Qt.ConnectionType.QueuedConnection)
        pont.recu.connect(self._sur_evenement_fenetre, Qt.ConnectionType.QueuedConnection)
        # La mini-fenêtre reflète les mêmes événements que l'écran principal.
        if getattr(self, "mini", None) is not None:
            pont.recu.connect(self.mini.sur_evenement, Qt.ConnectionType.QueuedConnection)
        self._ponts.append(pont)   # garder la référence (sinon ramassé)
        converter = Converter(Path(chemin), Path(dossier or "."),
                              on_log=lambda _m: None)
        return ServiceConversion(converter, on_evenement=pont.recu.emit)

    def _monter_convertir(self) -> None:
        # Remplace tout le contenu de la page générique « convertir » par l'écran réel
        # (qui porte son propre titre « Nouvelle conversion »).
        from trios_qt.page_convertir import PageConvertir
        page = self.pages["convertir"]
        disposition = page.layout()
        while disposition.count():
            element = disposition.takeAt(0)
            widget = element.widget()
            if widget is not None:
                widget.setParent(None)  # détache tout de suite (deleteLater est différé)
                widget.deleteLater()
        disposition.setContentsMargins(0, 0, 0, 0)
        self.page_convertir = PageConvertir(parent=page)
        disposition.addWidget(self.page_convertir, 1)

    def _monter_relecture(self) -> None:
        # Remplace la page générique « relecture » de la barre latérale par l'écran réel.
        from trios_qt.page_relecture import PageRelecture
        page = self.pages["relecture"]
        disposition = page.layout()
        while disposition.count():
            element = disposition.takeAt(0)
            widget = element.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        disposition.setContentsMargins(0, 0, 0, 0)
        self.page_relecture = PageRelecture(self._jetons)
        disposition.addWidget(self.page_relecture, 1)
        self.page_relecture.points_changes.connect(self.maj_compteur_relecture)
        self.page_relecture.enregistre.connect(lambda _ok: self.maj_compteur_relecture())
        self.page_relecture.ouvrir_demande.connect(self._choisir_document_a_relire)

    def _monter_reglages(self) -> None:
        # Remplace la page générique « reglages » de la barre latérale par l'écran réel.
        from trios_qt.page_reglages import PageReglages
        page = self.pages["reglages"]
        disposition = page.layout()
        while disposition.count():
            element = disposition.takeAt(0)
            widget = element.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        disposition.setContentsMargins(0, 0, 0, 0)
        self.page_reglages = PageReglages(self._jetons)
        disposition.addWidget(self.page_reglages, 1)
        # La carte d'état de clé (barre latérale) suit la clé saisie dans Réglages.
        self.page_reglages.cle_changee.connect(self._rafraichir_carte_cle)
        # Types de documents : sous-page atteinte depuis Réglages (hors barre latérale).
        self.page_reglages.gerer_types.connect(self._aller_types)
        self.page_reglages.modifier_type.connect(self._ouvrir_type)
        self.page_reglages.ajouter_lexique.connect(self._ajouter_au_lexique)
        self.page_reglages.consulter_lexique.connect(self._consulter_lexique)

    def _monter_plans(self) -> None:
        from trios_qt.page_plans import PagePlans
        page = self.pages["plans"]
        disposition = page.layout()
        while disposition.count():
            element = disposition.takeAt(0)
            widget = element.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        disposition.setContentsMargins(0, 0, 0, 0)
        self.page_plans = PagePlans(self._jetons)
        disposition.addWidget(self.page_plans, 1)
        self.page_plans.lancer_demande.connect(self._lancer_plans)

    def _monter_attente_plan(self) -> None:
        from trios_qt.page_attente_plan import PageAttentePlan
        self.page_attente_plan = PageAttentePlan(self._jetons)
        self.page_attente_plan.setProperty("classe", "page")
        self.pages["attente_plan"] = self.page_attente_plan
        self._pile.addWidget(self.page_attente_plan)
        self.page_attente_plan.arret_demande.connect(self._arreter_plans)
        self.page_attente_plan.mini_demande.connect(self._montrer_mini)
        self.page_attente_plan.ouvrir_dxf.connect(self._ouvrir_dans_systeme)
        self.page_attente_plan.ouvrir_dossier.connect(self._ouvrir_dossier_du_dxf)
        self._service_plans = None

    def _lancer_plans(self, travaux, params) -> None:
        from pathlib import Path

        from trios_qt import reglages
        gabarit = reglages.lire_gabarit()
        if not gabarit or not Path(gabarit).exists():
            # Avertissement NON modal : un QMessageBox.exec() figerait le fil d'interface tant que
            # personne ne clique (gel des tests pilotés par signal et de l'appli si l'appel vient
            # d'un flux automatique).
            self._avertir(
                "Gabarit manquant",
                "Choisis d'abord un gabarit de dossier dans Réglages > Plans "
                "pour produire le dossier (page de garde et liste des folios).")
            return
        from cad import dossier_plans
        champs = self.page_plans.carte_dossier.champs()
        sortie = Path(travaux[0][1]) / dossier_plans.nom_fichier_dossier(champs)

        self.page_attente_plan.definir_serie([Path(s).name for s, _ in travaux])
        pont = _PontEvenements()
        pont.recu.connect(self.page_attente_plan.sur_evenement, Qt.ConnectionType.QueuedConnection)
        pont.recu.connect(self._sur_evenement_plan, Qt.ConnectionType.QueuedConnection)
        self._ponts.append(pont)
        self._service_plans = self._fabrique_service_plans(travaux, params, pont.recu.emit)
        if hasattr(self._service_plans, "definir_dossier"):
            self._service_plans.definir_dossier(champs, gabarit, str(sortie))
        self.aller_a("attente_plan")
        self._service_plans.demarrer()

    def _avertir(self, titre: str, texte: str):
        # NON modal (.show(), pas .exec()) : n'attend aucun clic, donc ne fige jamais le fil
        # d'interface. Référence gardée (sinon ramassé aussitôt) et repère (titre, texte) pour les
        # tests, qui pilotent par signal et ne peuvent pas cliquer un modal.
        from PySide6.QtWidgets import QMessageBox
        boite = QMessageBox(QMessageBox.Icon.Information, titre, texte, parent=self)
        boite.setModal(False)
        boite.show()
        self._avertissements.append(boite)
        self._dernier_avertissement = (titre, texte)
        return boite

    def _sur_evenement_plan(self, e) -> None:
        # Mémorise le dernier dossier produit → la carte « Dossier » se prérempli au démarrage.
        if e.get("type") == "dossier_fini" and e.get("dxf"):
            from trios_qt import reglages
            reglages.ecrire_dernier_dossier(e["dxf"])

    def _fabrique_plans_reelle(self, travaux, params, on_evenement):
        from trios_qt.service_plans import ServicePlans
        return ServicePlans(travaux, params, on_evenement=on_evenement)

    def _arreter_plans(self) -> None:
        if self._service_plans is not None:
            self._service_plans.arreter()

    def _ouvrir_dossier_du_dxf(self, chemin_dxf) -> None:
        from pathlib import Path
        if chemin_dxf:
            self._ouvrir_dans_systeme(str(Path(chemin_dxf).parent))

    def _monter_mise_en_forme(self) -> None:
        from trios_qt.page_mise_en_forme import PageMiseEnForme
        page = self.pages["mise_en_forme"]
        disposition = page.layout()
        while disposition.count():
            element = disposition.takeAt(0)
            widget = element.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        disposition.setContentsMargins(0, 0, 0, 0)
        self.page_mise_en_forme = PageMiseEnForme(self._jetons)
        disposition.addWidget(self.page_mise_en_forme, 1)

    def _monter_types(self) -> None:
        from trios_qt.page_types import PageTypes
        self.page_types = PageTypes(self._jetons)
        self.page_types.setProperty("classe", "page")
        self.pages["types"] = self.page_types
        self._pile.addWidget(self.page_types)
        self.page_types.retour_reglages.connect(lambda: self.aller_a("reglages"))
        self.page_types.commencer_assistant.connect(self._assistant_type_a_venir)

    def _aller_types(self) -> None:
        # « Réglages » reste en surbrillance : Types est une sous-page des Réglages.
        self.boutons["reglages"].setChecked(True)
        self.aller_a("types")

    def _ouvrir_type(self, nom) -> None:
        self.page_types.selectionner_type(nom)
        self._aller_types()

    def _ajouter_au_lexique(self) -> None:
        from PySide6.QtWidgets import QFileDialog, QMessageBox
        from trios_qt import lexique_actions
        chemin, _ = QFileDialog.getOpenFileName(
            self, "Ajouter un Excel corrigé au lexique", "", "Classeurs Excel (*.xlsx)")
        if not chemin:
            return
        _ok, message = lexique_actions.ajouter(chemin)
        QMessageBox.information(self, "Lexique", message)

    def _consulter_lexique(self) -> None:
        from pathlib import Path
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtWidgets import QMessageBox
        from config import Config
        dossier = Path(Config.QUALITE_LEXIQUE_DOSSIER)
        if not dossier.exists():
            QMessageBox.information(
                self, "Lexique", "Aucun lexique pour l'instant. Ajoute un Excel corrigé "
                "ou retiens des formes pendant la relecture.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(dossier)))

    def _assistant_type_a_venir(self) -> None:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(
            self, "Nouveau type", "L'assistant « créer un type depuis une page exemple » arrive "
            "bientôt. En attendant : « Nouveau type », ou Dupliquer puis Modifier.")

    # ── Branchements Terminé / Relecture (étape 5) ───────────────────────
    def _voir_resume(self) -> None:
        if self._chemin_points_courant:
            self.ouvrir_termine_depuis(self._chemin_points_courant)
        else:
            self.aller_a("termine")

    def _relire_courant(self) -> None:
        if self._chemin_points_courant:
            self.ouvrir_relecture(self._chemin_points_courant)
        else:
            self.aller_a("relecture")

    def ouvrir_relecture(self, chemin_points, image_de_page=None) -> None:
        """Charge `<nom>_points.json` dans l'écran Relecture et l'affiche."""
        import relecture_modele as rm
        self._chemin_points_courant = chemin_points
        self._relecture_courante = rm.Relecture(chemin_points)
        self._excel_courant = str(self._relecture_courante.chemin_excel())
        if image_de_page is None:
            image_de_page = self._fournir_image_relecture(self._relecture_courante)
        self.page_relecture.definir_relecture(self._relecture_courante,
                                              image_de_page=image_de_page,
                                              retenir_lexique=self._retenir_dans_lexique)
        self.maj_compteur_relecture()
        self.aller_a("relecture")

    def _fournir_image_relecture(self, relecture):
        # Image d'une page : d'abord le dossier de travail, sinon régénérée du PDF dans un fil.
        from pathlib import Path

        from dossiers_travail import dossier_travail
        source = relecture.enveloppe.get("source")

        def fournir(page):
            if not source or not page:
                return None
            src = Path(source)
            if not src.exists():
                return None
            try:
                rendue = dossier_travail(src, "images_pdf") / f"page_{int(page):03d}.png"
                if rendue.exists():
                    return str(rendue)
                cache = dossier_travail(src, "relecture") / f"page_{int(page)}.png"
            except Exception:
                return None
            if cache.exists():
                return str(cache)
            self._regenerer_image(src, int(page), cache)
            return None
        return fournir

    @staticmethod
    def _retenir_dans_lexique(colonne, valeur_lue, valeur_retenue) -> None:
        # Ajoute la forme validée au lexique (code existant) ; ne jamais faire échouer l'écran.
        try:
            import lexique_reference
            lexique_reference.retenir_forme(colonne, valeur_lue, valeur_retenue)
        except Exception:
            pass

    def _regenerer_image(self, source, page, dest) -> None:
        from PySide6.QtCore import QThreadPool
        tache = _TacheImage(source, page, dest)
        tache.signaux.prete.connect(self.page_relecture.image_prete,
                                    Qt.ConnectionType.QueuedConnection)
        self._taches_image.append(tache)   # garder la référence jusqu'à la fin du fil
        QThreadPool.globalInstance().start(tache)

    # ── Outils « Ensuite » de l'écran Terminé (C) : fil de travail, jamais d'original écrit ──
    def _outil_demande(self, cle: str) -> None:
        travail = self._travail_outil(cle)
        if travail is None:
            return
        self.page_termine.afficher_resultat_outil("Travail en cours…")
        tache = _TacheOutil(travail)
        tache.signaux.fini.connect(self.page_termine.afficher_resultat_outil,
                                   Qt.ConnectionType.QueuedConnection)
        self._taches_image.append(tache)   # garder la référence jusqu'à la fin du fil
        from PySide6.QtCore import QThreadPool
        QThreadPool.globalInstance().start(tache)

    def _travail_outil(self, cle: str):
        """Appelable (exécuté dans un fil) qui fait le travail et rend un texte de résultat, ou
        None s'il n'y a rien à faire. Écrit uniquement sur des copies, jamais sur un original."""
        from pathlib import Path
        excel = self._excel_courant
        points = self._chemin_points_courant
        if cle == "formater":
            if not excel or not Path(excel).exists():
                return None
            copie = Path(excel).with_name(f"{Path(excel).stem}_mise_en_forme.xlsx")

            def _formater():
                from generer_classeur import reformatter_excel
                n = reformatter_excel(Path(excel), copie, on_log=lambda *a, **k: None)
                return f"Mise en forme : {copie.name} ({n} tableau(x))."
            return _formater
        if cle == "lexique":
            from PySide6.QtWidgets import QFileDialog
            chemin, _ = QFileDialog.getOpenFileName(
                self, "Excel corrigé à ajouter au lexique", "", "Classeur Excel (*.xlsx)")
            if not chemin:
                return None

            def _lexique():
                import lexique_reference
                bilan = lexique_reference.ajouter_au_lexique(Path(chemin))
                return f"Lexique : {bilan['ajoutees']} forme(s) nouvelle(s) sur {bilan['formes']}."
            return _lexique
        if cle == "auditer":
            if not points:
                return None

            def _auditer():
                return self._auditer_points(points)
            return _auditer
        if cle == "comparer":
            source = self._source_courante()

            def _comparer():
                return self._comparer_au_scan(source, excel)
            return _comparer
        return None

    def _source_courante(self):
        # Chemin du document source : relecture en mémoire, sinon l'enveloppe du points.json.
        import json
        from pathlib import Path
        if self._relecture_courante is not None:
            return self._relecture_courante.enveloppe.get("source")
        if self._chemin_points_courant and Path(self._chemin_points_courant).exists():
            env = json.loads(Path(self._chemin_points_courant).read_text(encoding="utf-8"))
            return env.get("source")
        return None

    @staticmethod
    def _auditer_points(chemin_points) -> str:
        import json
        from pathlib import Path
        env = json.loads(Path(chemin_points).read_text(encoding="utf-8"))
        pts = env.get("points", [])
        cellules = [p for p in pts if p.get("cellule_excel")]
        pages = [p for p in pts if not p.get("cellule_excel")]
        sortes = {}
        for p in cellules:
            sortes[p.get("sorte")] = sortes.get(p.get("sorte"), 0) + 1
        detail = ", ".join(f"{n} {s}" for s, n in sortes.items()) or "aucune"
        return (f"Audit : {len(cellules)} cellule(s) à vérifier ({detail}), "
                f"{len(pages)} page(s) signalée(s).")

    @staticmethod
    def _comparer_au_scan(source, excel) -> str:
        from pathlib import Path
        if not source or not Path(source).exists():
            return "Comparaison au scan : document source introuvable."
        journal = Path(excel).with_name(f"{Path(excel).stem}.jsonl") if excel else None
        if journal is None or not journal.exists():
            journal = Path(excel).with_name(f"{Path(excel).stem}_claude.jsonl") if excel else None
        if journal is None or not journal.exists():
            return "Comparaison au scan : journal de lecture introuvable à côté de l'Excel."
        from pathlib import Path as _P

        from converter import Converter
        conv = Converter(_P(source), _P(source).parent, on_log=lambda *a, **k: None)
        rapport = conv.verifier_conversion(reference=source, converti=str(journal))
        taux = rapport.get("concordance") if isinstance(rapport, dict) else None
        if taux is not None:
            return f"Comparaison au scan : concordance {taux * 100:.1f} %."
        return "Comparaison au scan terminée."

    def _choisir_document_a_relire(self) -> None:
        # Écran vide : choisir un _points.json (ou l'Excel à côté duquel il se trouve).
        import relecture_modele as rm
        from PySide6.QtWidgets import QFileDialog
        chemin, _ = QFileDialog.getOpenFileName(
            self, "Ouvrir un document à relire", "",
            "Points de relecture (*_points.json);;Classeur Excel (*.xlsx)")
        if not chemin:
            return
        points = rm.points_pour(chemin)
        if points is not None:
            self.ouvrir_relecture(str(points))

    def ouvrir_termine_depuis(self, chemin_points) -> None:
        """Construit un résumé minimal depuis le points.json et affiche l'écran Terminé."""
        import json
        from pathlib import Path
        env = json.loads(Path(chemin_points).read_text(encoding="utf-8"))
        points = env.get("points", [])
        self._excel_courant = env.get("excel") or None
        fichier = env.get("document") or Path(env.get("excel", "")).stem
        # Chiffres réels enregistrés à la fin de conversion ; repli sur le seul nom de fichier.
        resume = dict(env.get("resume") or {})
        resume.setdefault("fichier", fichier)
        self.page_termine.definir_resume(resume, points)
        self.aller_a("termine")

    def maj_compteur_relecture(self) -> None:
        # Compteur = points de cellule encore « À voir » (les mêmes que la liste de Relecture).
        import relecture_modele as rm
        if self._relecture_courante is not None:
            n = self._relecture_courante.a_voir_cellules()
        elif self._chemin_points_courant:
            n = rm.compter_a_voir_cellules(self._chemin_points_courant)
        else:
            n = self._points_a_relire
        pastille = getattr(self, "pastilles", {}).get("nav_relecture")
        if pastille is not None:
            pastille.setText(str(n))

    def _ouvrir_excel(self) -> None:
        self._ouvrir_dans_systeme(self._excel_courant)

    def _ouvrir_dossier(self) -> None:
        from pathlib import Path
        dossier = str(Path(self._excel_courant).parent) if self._excel_courant else None
        self._ouvrir_dans_systeme(dossier)

    @staticmethod
    def _ouvrir_dans_systeme(chemin) -> None:
        # Ouvre le fichier / dossier avec l'application par défaut du système (code existant).
        from pathlib import Path

        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        if chemin and Path(chemin).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(chemin)))

    def _construire_barre_laterale(self) -> QWidget:
        c = self._jetons["couleurs"]
        barre = QWidget()
        barre.setObjectName("barre_laterale")
        barre.setFixedWidth(LARGEUR_BARRE)
        colonne = QVBoxLayout(barre)
        colonne.setContentsMargins(16, 20, 16, 16)
        colonne.setSpacing(4)

        self._logo = QLabel()
        self._logo.setObjectName("logo")
        self._logo.setTextFormat(Qt.TextFormat.RichText)
        self._logo.setText(
            f'<span style="color:{c["rose_trios"]}">Trios</span>'
            f'<span style="color:{c["texte"]}">Seconverter</span>')
        colonne.addWidget(self._logo)
        colonne.addSpacing(18)

        for cle, libelle, marque in NAV_PRINCIPALE:
            colonne.addWidget(self._creer_entree(cle, libelle, marque))
        colonne.addStretch(1)
        for cle, libelle, marque in NAV_BAS:
            colonne.addWidget(self._creer_entree(cle, libelle, marque))

        colonne.addWidget(self._carte_etat())
        return barre

    def _creer_entree(self, cle: str, libelle: str, marque) -> QPushButton:
        c = self._jetons["couleurs"]
        bouton = QPushButton(f"  {libelle}")
        bouton.setObjectName(f"nav_{cle}")
        bouton.setProperty("classe", "nav")  # cible du style QSS commun aux entrées de nav
        bouton.setCheckable(True)
        bouton.setCursor(Qt.CursorShape.PointingHandCursor)
        bouton.setIconSize(QSize(TAILLE_ICONE, TAILLE_ICONE))
        # Icône teintée : texte_secondaire au repos, rose quand l'entrée est active.
        icone_repos = icones.charger_icone(cle, c["texte_secondaire"], TAILLE_ICONE)
        icone_actif = icones.charger_icone(cle, c["rose_trios"], TAILLE_ICONE)
        bouton.setIcon(icone_repos)
        bouton.toggled.connect(
            lambda actif, b=bouton, r=icone_repos, a=icone_actif: b.setIcon(a if actif else r))
        bouton.clicked.connect(lambda _=False, k=cle: self.aller_a(k))
        self._groupe.addButton(bouton)
        self.boutons[cle] = bouton
        if marque:
            self._ajouter_pastille(bouton, marque)

        page = QWidget()
        page.setObjectName(f"page_{cle}")
        page.setProperty("classe", "page")  # reçoit le fond général (QSS)
        disposition = QVBoxLayout(page)
        disposition.setContentsMargins(40, 36, 40, 36)
        titre = QLabel(libelle)
        titre.setObjectName("titre_ecran")
        disposition.addWidget(titre)
        disposition.addStretch(1)
        self.pages[cle] = page
        self._pile.addWidget(page)
        return bouton

    def _ajouter_pastille(self, bouton: QPushButton, marque: str) -> None:
        # Pastille alignée à droite de l'entrée : compteur (Relecture) ou « bêta » (Plans → DXF).
        rangee = QHBoxLayout(bouton)
        rangee.setContentsMargins(0, 0, 10, 0)
        rangee.addStretch(1)
        if marque == "compteur":
            pastille = QLabel(str(self._points_a_relire))
            pastille.setObjectName("pastille_compteur")
        else:
            pastille = QLabel("bêta")
            pastille.setObjectName("pastille_beta")
        pastille.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        pastille.setFixedHeight(theme.HAUTEUR_PASTILLE)  # pilule, pas bloc pleine hauteur
        rangee.addWidget(pastille, 0, Qt.AlignmentFlag.AlignVCenter)
        self.pastilles = getattr(self, "pastilles", {})
        self.pastilles[bouton.objectName()] = pastille

    def _carte_etat(self) -> QWidget:
        import interface_helpers
        from config import Config

        carte = QWidget()
        carte.setObjectName("carte_etat")
        disposition = QVBoxLayout(carte)
        disposition.setContentsMargins(12, 10, 12, 10)
        disposition.setSpacing(2)

        modele = interface_helpers.nom_modele_lisible(
            getattr(Config, "CLAUDE_OCR_MODEL", "")) or "—"
        modele = modele.split(" — ")[0]   # carte étroite : sans la mention « recommandé »
        self.etiquette_modele = QLabel(modele)
        self.etiquette_modele.setObjectName("etat_modele")

        ligne_cle = QHBoxLayout()
        ligne_cle.setContentsMargins(0, 0, 0, 0)
        ligne_cle.setSpacing(6)
        self.pastille_cle = QLabel()
        self.pastille_cle.setObjectName("etat_pastille_cle")
        self.pastille_cle.setFixedSize(8, 8)
        self.etiquette_cle = QLabel()
        self.etiquette_cle.setObjectName("etat_cle")
        ligne_cle.addWidget(self.pastille_cle, 0, Qt.AlignmentFlag.AlignVCenter)
        ligne_cle.addWidget(self.etiquette_cle, 1)

        self.etiquette_version = QLabel("Version 2.0 · aperçu")
        self.etiquette_version.setObjectName("etat_version")
        disposition.addWidget(self.etiquette_modele)
        disposition.addLayout(ligne_cle)
        disposition.addWidget(self.etiquette_version)
        # Carte cliquable : saisir / coller la clé API (persistée entre sessions).
        carte.setCursor(Qt.CursorShape.PointingHandCursor)
        carte.mousePressEvent = lambda _e: self._saisir_cle_api()
        self._rafraichir_carte_cle()
        return carte

    def _rafraichir_carte_cle(self) -> None:
        import interface_helpers
        from config import Config
        c = self._jetons["couleurs"]
        etat = interface_helpers.etat_cle_api(getattr(Config, "CLAUDE_API_KEY", ""))
        self.couleur_cle = c["succes"] if etat == "configurée" else c["a_relire"]
        self.pastille_cle.setStyleSheet(
            f"background-color: {self.couleur_cle}; border-radius: 4px;")
        self.etiquette_cle.setText(f"clé {etat}")

    def definir_cle_api(self, cle: str) -> None:
        """Enregistre la clé (persistée), la pose dans Config et rafraîchit la carte d'état."""
        from config import Config
        from trios_qt import reglages
        cle = (cle or "").strip()
        reglages.ecrire_cle_api(cle)
        Config.CLAUDE_API_KEY = cle
        self._rafraichir_carte_cle()

    def _saisir_cle_api(self) -> None:
        from PySide6.QtWidgets import QInputDialog, QLineEdit
        from config import Config
        texte, ok = QInputDialog.getText(
            self, "Clé API Anthropic", "Colle ta clé API (sk-…) :",
            QLineEdit.EchoMode.Password, getattr(Config, "CLAUDE_API_KEY", ""))
        if ok:
            self.definir_cle_api(texte)

    def aller_a(self, cle: str) -> None:
        page = self.pages[cle]
        self._pile.setCurrentWidget(page)
        bouton = self.boutons.get(cle)   # les écrans hors nav (traitement) n'ont pas de bouton
        if bouton is not None and not bouton.isChecked():
            bouton.setChecked(True)
        animations.fondu_entree(page, self._duree, self._courbe)

    def ecran_courant(self) -> str:
        courant = self._pile.currentWidget()
        for cle, page in self.pages.items():
            if page is courant:
                return cle
        return ""
