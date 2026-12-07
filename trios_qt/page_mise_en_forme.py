"""Écran Mise en forme Excel (phase 2F) : deux cartes toujours visibles.

« Mettre en forme un Excel » (generer_classeur.reformatter_excel, comme _start_format et l'outil
« Mettre en forme » de l'écran Terminé) et « Reprendre les espacements du PDF »
(generer_classeur.appliquer_espacements_pdf, comme _start_spacing_update). Le travail se fait dans
un fil (avancement et résultat à l'écran, bouton « Ouvrir le fichier produit »). Le fichier
d'origine n'est jamais écrit : la sortie est un fichier séparé (_formaté.xlsx / _espacé.xlsx).
"""
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from trios_qt import theme


class _Signaux(QObject):
    progres = Signal(int, int)
    fini = Signal(int, str)
    erreur = Signal(str)


class _Tache(QRunnable):
    """Exécute un travail (reformatage / espacements) dans un fil ; ne lève jamais vers l'UI."""

    def __init__(self, travail, signaux):
        super().__init__()
        self._travail = travail
        self._signaux = signaux

    def run(self):
        try:
            n, sortie = self._travail(self._signaux.progres.emit)
        except Exception as exc:
            self._signaux.erreur.emit(str(exc))
            return
        self._signaux.fini.emit(n, str(sortie))


class PageMiseEnForme(QWidget):
    """Deux cartes (mise en forme / espacements) ; moteur = generer_classeur, non dupliqué."""

    def __init__(self, jetons: dict | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("page_mise_en_forme")
        self._jetons = jetons or theme.charger_jetons()
        self._sorties = {}      # carte -> chemin du dernier fichier produit
        self._taches = []       # références des fils en cours
        self._construire()

    # ── Construction ──────────────────────────────────────────────────
    def _construire(self) -> None:
        colonne = QVBoxLayout(self)
        colonne.setContentsMargins(28, 24, 28, 20)
        colonne.setSpacing(16)
        titre = QLabel("Mise en forme Excel", self)
        titre.setObjectName("titre_ecran")
        colonne.addWidget(titre)
        sous = QLabel("Deux outils séparés. Le fichier d'origine n'est jamais modifié : "
                      "le résultat est enregistré à côté.", self)
        sous.setObjectName("sous_titre_ecran")
        sous.setWordWrap(True)
        colonne.addWidget(sous)
        colonne.addWidget(self._carte_format())
        colonne.addWidget(self._carte_espacements())
        colonne.addStretch(1)

    def _champ_fichier(self, cadre, libelle, filtre, au_choix=None) -> QLineEdit:
        cadre.layout().addWidget(QLabel(libelle, cadre))
        ligne = QHBoxLayout()
        champ = QLineEdit(cadre)
        ligne.addWidget(champ, 1)
        bouton = QPushButton("Parcourir…", cadre)
        bouton.setObjectName("action_secondaire")
        bouton.clicked.connect(lambda: self._parcourir(champ, filtre, au_choix))
        ligne.addWidget(bouton, 0)
        cadre.layout().addLayout(ligne)
        return champ

    def _parcourir(self, champ, filtre, au_choix) -> None:
        if filtre == "DOSSIER":
            chemin = QFileDialog.getExistingDirectory(self, "Dossier de sortie")
        else:
            chemin, _ = QFileDialog.getOpenFileName(self, "Choisir un fichier", "", filtre)
        if chemin:
            champ.setText(chemin)
            if au_choix is not None:
                au_choix(chemin)

    def _carte_format(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)
        titre = QLabel("Mettre en forme un Excel", cadre)
        titre.setObjectName("carte_titre")
        v.addWidget(titre)
        self.champ_excel_a = self._champ_fichier(
            cadre, "Fichier Excel à reformater", "Classeur Excel (*.xlsx)",
            au_choix=lambda c: self.champ_sortie_a.setText(str(Path(c).parent)))
        self.champ_sortie_a = self._champ_fichier(cadre, "Dossier de sortie", "DOSSIER")
        self.bouton_formater = QPushButton("Mettre en forme", cadre)
        self.bouton_formater.setObjectName("action_principale")
        self.bouton_formater.clicked.connect(lambda: self.formater())
        v.addWidget(self.bouton_formater, 0, Qt.AlignmentFlag.AlignLeft)
        self.barre_a = self._barre(cadre)
        v.addWidget(self.barre_a)
        self.statut_a = QLabel("", cadre)
        self.statut_a.setObjectName("etat_cle")
        v.addWidget(self.statut_a)
        self.bouton_ouvrir_a = QPushButton("Ouvrir le fichier produit", cadre)
        self.bouton_ouvrir_a.setObjectName("action_secondaire")
        self.bouton_ouvrir_a.setVisible(False)
        self.bouton_ouvrir_a.clicked.connect(lambda: self._ouvrir("a"))
        v.addWidget(self.bouton_ouvrir_a, 0, Qt.AlignmentFlag.AlignLeft)
        return cadre

    def _carte_espacements(self) -> QWidget:
        cadre = QFrame(self)
        cadre.setObjectName("carte_etat")
        v = QVBoxLayout(cadre)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)
        titre = QLabel("Reprendre les espacements du PDF", cadre)
        titre.setObjectName("carte_titre")
        v.addWidget(titre)
        self.champ_excel_b = self._champ_fichier(
            cadre, "Fichier Excel à espacer", "Classeur Excel (*.xlsx)",
            au_choix=lambda c: self.champ_sortie_b.setText(str(Path(c).parent)))
        self.champ_pdf_b = self._champ_fichier(cadre, "PDF source des espacements", "PDF (*.pdf)")
        self.champ_sortie_b = self._champ_fichier(cadre, "Dossier de sortie", "DOSSIER")
        self.bouton_espacer = QPushButton("Reprendre les espacements", cadre)
        self.bouton_espacer.setObjectName("action_principale")
        self.bouton_espacer.clicked.connect(lambda: self.espacer())
        v.addWidget(self.bouton_espacer, 0, Qt.AlignmentFlag.AlignLeft)
        self.barre_b = self._barre(cadre)
        v.addWidget(self.barre_b)
        self.statut_b = QLabel("", cadre)
        self.statut_b.setObjectName("etat_cle")
        v.addWidget(self.statut_b)
        self.bouton_ouvrir_b = QPushButton("Ouvrir le fichier produit", cadre)
        self.bouton_ouvrir_b.setObjectName("action_secondaire")
        self.bouton_ouvrir_b.setVisible(False)
        self.bouton_ouvrir_b.clicked.connect(lambda: self._ouvrir("b"))
        v.addWidget(self.bouton_ouvrir_b, 0, Qt.AlignmentFlag.AlignLeft)
        return cadre

    def _barre(self, cadre) -> QProgressBar:
        barre = QProgressBar(cadre)
        barre.setObjectName("relecture_barre")
        barre.setTextVisible(False)
        barre.setFixedHeight(4)
        barre.setValue(0)
        return barre

    # ── Sorties ───────────────────────────────────────────────────────
    def sortie_format(self):
        src = Path(self.champ_excel_a.text().strip())
        dossier = self.champ_sortie_a.text().strip()
        base = Path(dossier) if dossier else src.parent
        return src, base / f"{src.stem}_formaté.xlsx"

    def sortie_espacements(self):
        src = Path(self.champ_excel_b.text().strip())
        dossier = self.champ_sortie_b.text().strip()
        base = Path(dossier) if dossier else src.parent
        return src, base / f"{src.stem}_espacé.xlsx"

    # ── Lancements ────────────────────────────────────────────────────
    def formater(self, synchrone=False):
        src, sortie = self.sortie_format()
        if not self.champ_excel_a.text().strip() or not src.exists():
            self.statut_a.setText("Choisis un fichier Excel existant.")
            return None

        def travail(progres):
            from generer_classeur import reformatter_excel
            n = reformatter_excel(src, sortie, on_log=lambda *a, **k: None,
                                  on_progress=progres)
            return n, sortie
        return self._lancer("a", travail, synchrone,
                            lambda n: f"{n} tableau(x) mis en forme → {sortie.name}")

    def espacer(self, synchrone=False):
        src, sortie = self.sortie_espacements()
        pdf = Path(self.champ_pdf_b.text().strip())
        if not self.champ_excel_b.text().strip() or not src.exists() or not pdf.exists():
            self.statut_b.setText("Choisis un Excel et un PDF existants.")
            return None

        def travail(progres):
            from generer_classeur import appliquer_espacements_pdf
            n = appliquer_espacements_pdf(src, pdf, sortie, on_log=lambda *a, **k: None,
                                          on_progress=progres)
            return n, sortie
        return self._lancer("b", travail, synchrone,
                            lambda n: f"{n} cellule(s) espacée(s) → {sortie.name}")

    def _lancer(self, carte, travail, synchrone, resume):
        barre = getattr(self, f"barre_{carte}")
        statut = getattr(self, f"statut_{carte}")
        barre.setRange(0, 0)
        statut.setText("En cours…")
        if synchrone:
            n, sortie = travail(lambda *a: None)
            self._fin(carte, n, str(sortie), resume)
            return Path(sortie)
        signaux = _Signaux()
        signaux.progres.connect(lambda c, t: self._progres(carte, c, t))
        signaux.fini.connect(lambda n, s: self._fin(carte, n, s, resume))
        signaux.erreur.connect(lambda m: self._erreur(carte, m))
        tache = _Tache(travail, signaux)
        self._taches.append(tache)
        QThreadPool.globalInstance().start(tache)
        return None

    def _progres(self, carte, courant, total) -> None:
        barre = getattr(self, f"barre_{carte}")
        barre.setRange(0, total or 0)
        barre.setValue(courant)

    def _fin(self, carte, n, sortie, resume) -> None:
        self._sorties[carte] = sortie
        getattr(self, f"barre_{carte}").setRange(0, 1)
        getattr(self, f"barre_{carte}").setValue(1)
        getattr(self, f"statut_{carte}").setText(resume(n))
        getattr(self, f"bouton_ouvrir_{carte}").setVisible(True)

    def _erreur(self, carte, message) -> None:
        getattr(self, f"barre_{carte}").setRange(0, 1)
        getattr(self, f"statut_{carte}").setText(f"Échec : {message}")

    def _ouvrir(self, carte) -> None:
        chemin = self._sorties.get(carte)
        if not chemin:
            return
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(chemin)))
