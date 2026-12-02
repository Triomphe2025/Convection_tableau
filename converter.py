"""
Moteur de conversion TriosSeconverter.

Orchestre le pipeline complet :
  - Mode Word  : extraction images → OCR → Excel
  - Mode PDF   : extraction couche texte PDF → Excel (plus rapide, sans Tesseract)

Utilise des callbacks de progression pour l'interface graphique.
"""

import re
import json
import time
import logging
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from recuperer_image import ImageExtractor, ImageStorage
from generer_classeur import generer_excel, numero_page
from ocr_processor import BornierTableExtractor
from config import Config
from dossiers_travail import dossier_travail
from template import TableTemplate, DEFAULT_TEMPLATE
import evenements as ev


class ConnexionPerdue(RuntimeError):
    """Coupure réseau / API persistante : la conversion s'arrête, les pages lues sont gardées.

    Message prêt à montrer tel quel ; aucun classeur Excel n'est écrit pour ce document.
    """


@contextmanager
def _mode_ocr_tesseract():
    """Force OCR_MODE='tesseract' le temps d'une lecture, puis le restaure.

    BornierTableExtractor.extract() et PdfTableExtractor délèguent à Claude
    quand OCR_MODE='claude' : sans ce verrou, la « seconde lecture
    indépendante » reprendrait le moteur à contrôler (et coûterait des appels API).
    """
    ancien = Config.OCR_MODE
    Config.OCR_MODE = 'tesseract'
    try:
        yield
    finally:
        Config.OCR_MODE = ancien


def nombre_alertes(result: Dict) -> int:
    """Alertes d'une page pour l'ordre de validation : cellules, plus 1 si scan dégradé ;
    une ligne d'information (mots cachés ignorés) n'est pas une alerte."""
    return (sum(1 for a in result.get('a_verifier') or [] if a.get('type') != 'information')
            + bool((result.get('controle_page') or {}).get('degradee')))


def taux_divergence(result: Dict) -> float:
    """Divergence Claude / Tesseract d'une page dégradée (0 sinon) : la plus forte d'abord."""
    controle = result.get('controle_page') or {}
    return (controle.get('taux') or 0.0) if controle.get('degradee') else 0.0


def _cellules_donnees(result: Dict) -> List[list]:
    """Cellules des lignes de données (format pivot) d'une page, pour la lecture en direct."""
    return [r.get('cells') for r in (result.get('rows') or []) if r.get('type') == 'data']


def _noop_evenement(_e):
    """Puits d'événements par défaut (aucun écouteur) ; sert de sentinelle repérable."""
    return None


class Converter:
    """
    Pipeline complet avec callbacks de progression.

    Args:
        word_file:        Chemin vers le fichier source — .docx (Word avec images)
                          ou .pdf (PDF avec couche texte vectorielle).
        output_dir:       Dossier de destination (classeur Excel créé ici)
        template:         Modèle de tableau à utiliser (None = défaut bornier)
        tables_word_file: (Optionnel) Fichier Word contenant des tableaux déjà structurés
                          à fusionner dans la feuille « tableaux word » du classeur Excel.
        on_progress:      Callback(pct: float, message: str) — pct dans [0, 1]
        on_log:           Callback(message: str)
        on_validation:    (Optionnel) Callback(page_done, page_total,
                          result, image_path) → str|None
                          Appelé après chaque page extraite avec succès.
                          Retourne un commentaire (str) ou None si approuvée.
                          Le commentaire est stocké dans result['user_comment'].
        on_column_mapping: (Optionnel) Callback(candidate_blocks,
                          template_columns, image_path)
                          -> Optional[Dict[str, List[int]]]
                          Appelé quand le template dépasse
                          Config.MAX_AUTO_COLUMNS colonnes, pour demander un
                          classement manuel bloc→colonne. None = comportement
                          automatique standard (aucune interaction).
        on_wide_template_confirm: (Optionnel) Callback(template_columns,
                          ocr_mode) -> bool
                          Appelé quand le template dépasse
                          Config.MAX_AUTO_COLUMNS colonnes ET que le moteur
                          OCR actif n'est pas 'tesseract' (donc sans mapping
                          bloc→colonne possible). Retourne False pour annuler
                          la conversion. None = pas de confirmation, seul un
                          avertissement est loggé.
        cancel_event:     (Optionnel) threading.Event — settée par
                          l'utilisateur pour arrêter la conversion en cours.
                          Vérifiée entre chaque image/page ; les résultats
                          déjà extraits sont conservés (arrêt coopératif,
                          jamais de kill de thread).
    """

    def __init__(
        self,
        word_file: Path,
        output_dir: Path,
        template: Optional[TableTemplate] = None,
        tables_word_file: Optional[Path] = None,
        on_progress: Optional[Callable[[float, str], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
        on_evenement: Optional[Callable] = None,
        on_validation: Optional[Callable] = None,
        on_column_mapping: Optional[Callable] = None,
        on_wide_template_confirm: Optional[Callable] = None,
        cancel_event: Optional[threading.Event] = None,
    ):
        self.word_file = Path(word_file)
        self.output_dir = Path(output_dir)
        self.template = template or DEFAULT_TEMPLATE
        self.tables_word_file = Path(tables_word_file) if tables_word_file else None
        self._on_progress = on_progress or (lambda p, m: None)
        self._on_log = on_log or (lambda m: None)
        # Événements structurés (étape 2) : émis EN PLUS de on_progress / on_log, pour une
        # interface qui suit le détail. Absent par défaut → rien ne change pour l'existant.
        # Sentinelle repérable : permet de savoir si un écouteur réel est branché (aperçu de page
        # au PAGE_DEBUT seulement alors ; aucun coût en ligne de commande / campagne).
        self._on_evenement = on_evenement if on_evenement is not None else _noop_evenement
        self._on_validation = on_validation  # None = pas de validation interactive
        self._on_column_mapping = on_column_mapping  # None = mapping auto standard
        self._on_wide_template_confirm = on_wide_template_confirm  # None = pas de confirmation
        self._cancel_event = cancel_event  # None = pas d'annulation possible
        # Lecture Tesseract de chaque page scannée (positions d'origine), gardée pour
        # la double lecture et le contrôle de conservation sans 2e OCR.
        self._lectures_tesseract: Dict[int, object] = {}
        self._derniers_resultats: Optional[List[Dict]] = None  # lus par verifier_conversion
        self._t0 = time.monotonic()  # début de la conversion (durée des statistiques de lecture)
        # Pages à présenter à la validation interactive, une fois le document entier lu et
        # contrôlé : {'result', 'image' (fonction → chemin), 'relire' (image, feedback →
        # résultat, ou None), 'moteur', 'page_pdf' (positions à recalculer, ou None)}.
        self._a_valider: List[Dict] = []
        self._lexique = None
        # Le fil du compteur de lignes et celui de Tesseract (positions) peuvent demander la
        # même page : une seule lecture Tesseract par page, l'autre fil la reprend en mémoire.
        self._verrou_tesseract = threading.Lock()
        self._compte_lignes = None   # Future : {page du PDF: compte}, ou None
        self._comptes_lignes: Dict[int, Dict] = {}
        # Pages dont les zones (par ligne) ont déjà été émises (page_lue) : page_zones ne les
        # réémet pas une fois la lecture Tesseract prête.
        self._pages_zones_emises: set = set()

    # ── Helpers ───────────────────────────────────────────────────────

    def _log(self, msg: str) -> None:
        logging.info(msg)
        self._on_log(msg)

    def _journaliser_routage(self, numero: int, total: int, diagnostic: Dict) -> None:
        """Journalise le traitement choisi pour une page PDF (routage par nature)."""
        from pdf_extractor import OCR_INVISIBLE, SCAN, VECTORIEL, motif_page_ignoree
        nature = diagnostic.get('nature')
        images = round(diagnostic.get('couverture', 0.0) * 100)
        libelles = {
            VECTORIEL: "texte vectoriel → lecture de la couche texte (sans OCR)",
            OCR_INVISIBLE: "couche OCR invisible → couche ignorée, traitée en scan",
            SCAN: "scan → OCR",
        }
        if nature in libelles:
            illisibles = diagnostic.get('illisibles', 0)
            note = (f", {illisibles} caractères en police sans table Unicode (décodés en local, "
                    f"sans appel API)" if nature == VECTORIEL and illisibles else "")
            self._log(f"  Page {numero}/{total} : {libelles[nature]}, images = {images} %{note}")
        else:
            self._log(
                f"  page {numero} ignorée : {motif_page_ignoree(diagnostic)}, "
                f"images = {images} % de la page"
            )
        etiquettes = {VECTORIEL: 'vectoriel', OCR_INVISIBLE: 'ocr_invisible', SCAN: 'scan'}
        self._emettre(ev.ANALYSE, page=numero, total=total,
                      nature=etiquettes.get(nature, 'ignoree'))

    def _progress(self, pct: float, msg: str) -> None:
        self._on_progress(pct, msg)

    def _emettre(self, type_: str, **champs) -> None:
        # Un écouteur qui lève ne doit jamais faire échouer la conversion (une ligne de journal).
        try:
            self._on_evenement(ev.Evenement(type=type_, **champs))
        except Exception:
            logging.exception("écouteur d'événement ignoré")

    def _a_apercu(self) -> bool:
        """Un écouteur d'événements réel est-il branché ? Sinon, pas d'aperçu de page."""
        return self._on_evenement is not _noop_evenement

    def _emettre_alertes_pages(self, resultats: List[Dict]) -> None:
        """Un événement page_alerte par page portant des alertes (resultat['a_verifier'])."""
        for r in resultats:
            messages = [a.get('message') for a in (r.get('a_verifier') or []) if a.get('message')]
            if messages:
                self._emettre(ev.PAGE_ALERTE, page=r.get('_page_pdf'),
                              page_imprimee=numero_page(r), alertes=messages)

    def _zones_page(self, lecture, resultat: Dict) -> Optional[List[Dict]]:
        """Zones par ligne de la page (positions_scan), ou None ; ne lève jamais."""
        if lecture is None:
            return None
        try:
            from positions_scan import zones_par_ligne
            return zones_par_ligne(resultat.get('rows', []), list(self.template.columns), lecture)
        except Exception:
            return None

    def _attacher_zones(self, resultat: Dict, lecture, colonnes: List[str]) -> None:
        """Attache à la page scannée ses zones par ligne et ses bornes de colonnes (0–1) : c'est
        ce que points_relire lit pour situer chaque cellule colorée sur l'image. Ne lève jamais."""
        zones = self._zones_page(lecture, resultat)
        if not zones:
            return
        resultat['zones'] = zones
        try:
            from positions_scan import bornes_normalisees
            bornes = bornes_normalisees(colonnes, lecture)
        except Exception:
            bornes = None
        if bornes:
            resultat['bornes_colonnes'] = bornes

    def _emettre_page_zones(self, page: int, resultat: Dict, lecture) -> None:
        """Émet page_zones quand la lecture Tesseract d'une page est prête après son page_lue."""
        if page in self._pages_zones_emises:
            return
        zones = resultat.get('zones') or self._zones_page(lecture, resultat)
        if zones:
            self._pages_zones_emises.add(page)
            self._emettre(ev.PAGE_ZONES, page=page,
                          page_imprimee=numero_page(resultat), zones=zones)

    def _est_annule(self) -> bool:
        """Vrai si l'utilisateur a demandé l'arrêt de la conversion."""
        return self._cancel_event is not None and self._cancel_event.is_set()

    def _verifier_template_large(self) -> None:
        """Avertit (et si moteur vision, demande confirmation) si le template
        dépasse Config.MAX_AUTO_COLUMNS colonnes — évite le silence total en
        mode Claude Vision où le mapping bloc→colonne par image n'existe pas.
        """
        n = len(self.template.columns)
        seuil = Config.MAX_AUTO_COLUMNS
        if n <= seuil:
            return
        ocr_mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()
        self._log(
            f"⚠ Modèle « {self.template.name} » à {n} colonnes"
            f" (> {seuil} recommandées) — classification automatique"
            f" moins fiable avec le moteur {ocr_mode}."
        )
        # Mode tesseract : le mapping bloc→colonne par image (on_column_mapping)
        # couvre déjà ce cas — cette confirmation ne concerne que les moteurs
        # vision, qui n'ont pas de notion de blocs pixel à faire classer.
        if ocr_mode == 'tesseract' or self._on_wide_template_confirm is None:
            return
        ok = self._on_wide_template_confirm(list(self.template.columns), ocr_mode)
        if not ok:
            raise RuntimeError(
                "Conversion annulée — modèle trop large pour ce moteur."
            )

    # ── Pipeline ──────────────────────────────────────────────────────

    def run(self) -> Dict:
        """Exécute le pipeline ; émet ERREUR avant de propager toute exception (reste inchangé)."""
        try:
            return self._executer()
        except Exception as exc:
            self._emettre(ev.ERREUR, message=str(exc))
            raise

    def _executer(self) -> Dict:
        """
        Exécute le pipeline de conversion.

        Mode Word (.docx)              : extraction images → OCR → Excel
        Mode PDF  — tesseract/docling  : extraction couche texte PDF → Excel
        Mode PDF  — claude/ollama/hybrid : rastérisation page par page → OCR vision

        Returns:
            dict : tableaux, total, excel (Path)

        Raises:
            RuntimeError si une étape critique échoue.
        """
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._verifier_template_large()
        self._a_valider = []
        self._emettre(ev.PHASE, etat='analyse')

        source_ext = self.word_file.suffix.lower()
        self._verifier_moteurs()
        self._compte_lignes = (
            self._lancer_compte_lignes() if source_ext == '.pdf' and (
                Config.CONTROLE_LIGNES or Config.CONTROLE_LIGNES_VECTORIEL) else None)

        self._emettre(ev.PHASE, etat='lecture')
        if source_ext == '.pdf':
            _ocr_mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()
            if _ocr_mode in ('claude', 'ollama', 'hybrid', 'agent'):
                # Modes vision : rastériser le PDF page par page et envoyer
                # les images au moteur OCR (contourne la couche texte PDF
                # qui peut être imprécise sur les documents industriels).
                ocr_results, extractor = self._extraire_pdf_comme_images()
            else:
                ocr_results, extractor = self._extraire_depuis_pdf()
            saved = 0
        elif source_ext == '.jsonl':
            ocr_results, extractor = self._extraire_depuis_log()
            saved = 0
        elif self.word_file.is_dir():
            ocr_results, extractor = self._extraire_depuis_images()
            saved = 0
        else:
            saved, ocr_results, extractor = self._extraire_depuis_word()

        ok = sum(1 for r in ocr_results if r.get('success'))
        self._derniers_resultats = ocr_results
        if getattr(Config, 'POSITIONS_ORIGINALES', False) and source_ext != '.pdf':
            raison = ("rejeu sans le PDF" if source_ext == '.jsonl'
                      else "source Word ou images, sans page PDF à relire")
            self._log(f"  positions d'origine non recalculées : {raison}")

        if self._est_annule():
            self._log(
                f"  ⏹ Conversion arrêtée par l'utilisateur —"
                f" {ok}/{len(ocr_results)} tableau(x) extrait(s) avant l'arrêt."
            )
        self._log(f"  → {ok} / {len(ocr_results)} tableaux extraits.")
        self._progress(0.65, f"Extraction terminée : {ok}/{len(ocr_results)} tableaux.")
        if not self._est_annule():
            self._emettre(ev.PHASE, etat='controles')
            if self._compte_lignes is not None:
                self._controle_lignes(ocr_results)
            self._controler_qualite(ocr_results)
            self._emettre_alertes_pages(ocr_results)
            self._valider_document(ocr_results)

        # ── Import tableaux Word structurés (optionnel) ───────────────
        # Les tableaux Word sont gardés SÉPARÉS des résultats OCR afin
        # de ne pas perturber la mise en forme du pied de page de la
        # feuille « Borniers ». Ils seront placés dans une feuille dédiée
        # « tableaux word » dans le classeur Excel.
        word_results: List[Dict] = []

        if self.tables_word_file and self.tables_word_file.exists():
            self._log(
                f"Étape 2b — Import tableaux Word : {self.tables_word_file.name}…"
            )
            self._progress(0.66, "Import tableaux Word…")

            suffix = self.tables_word_file.suffix.lower()
            if suffix != '.docx':
                self._log(
                    f"  ✗ Format non supporté ({suffix}) — "
                    f"utilisez un fichier .docx (pas .doc)."
                )
            else:
                try:
                    from word_table_importer import WordTableImporter
                    importer = WordTableImporter(extractor)
                    word_results = importer.extract_tables(self.tables_word_file)

                    if not word_results:
                        self._log(
                            "  ⚠ Aucun tableau valide trouvé dans le fichier Word."
                            " Vérifiez que le document contient des tableaux avec"
                            " au moins une ligne de données."
                        )
                    else:
                        self._log(
                            f"  → {len(word_results)} tableau(x) trouvé(s) :"
                        )
                        for r in word_results:
                            meta = r.get('metadata', {})
                            bornier = meta.get('BORNIER', '—')
                            page = meta.get('PAGE', '—')
                            n_data = sum(
                                1 for row in r.get('rows', [])
                                if row.get('type') == 'data'
                            )
                            self._log(
                                f"     Bornier={bornier}  "
                                f"Page={page}  "
                                f"Lignes={n_data}"
                            )
                        self._log(
                            f"  ✓ {len(word_results)} tableau(x) Word → "
                            f"feuille 'tableaux word' (séparée des borniers OCR)."
                        )

                except Exception as exc:
                    self._log(
                        f"  ✗ Erreur import tableaux Word : {exc}"
                    )
                    import traceback
                    self._log(traceback.format_exc())

        elif self.tables_word_file:
            self._log(
                f"  ✗ Fichier Word tableaux introuvable : {self.tables_word_file}"
            )

        # ── Génération du classeur Excel ──────────────────────────────
        self._emettre(ev.PHASE, etat='excel')
        self._log("Génération du classeur Excel…")
        self._progress(0.68, "Génération Excel…")

        source_stem = self.word_file.stem if self.word_file.is_file() else self.word_file.name
        excel_path = self.output_dir / f"{source_stem}.xlsx"
        dispo_excel = None
        try:
            dispo_excel = generer_excel(
                ocr_results, extractor, excel_path,
                word_results=word_results if word_results else None,
                on_log=self._log,
            )
            self._log(f"  → {excel_path.name} enregistré dans :")
            self._log(f"     {excel_path.parent}")
        except Exception as exc:
            self._log(f"  ⚠ Avertissement Excel : {exc}")

        self._progress(1.0, "Conversion terminée !")
        self._log("Conversion terminée avec succès.")

        # Chemins des journaux selon le mode OCR
        mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()
        source_stem_r = (
            self.word_file.stem if self.word_file.is_file() else self.word_file.name
        )
        log_path_out = None
        log_ollama_path_out = None

        if mode in ('claude', 'hybrid'):
            c = self.output_dir / f"{source_stem_r}_claude.jsonl"
            if c.exists():
                log_path_out = c

        if mode in ('ollama', 'hybrid'):
            # Retourner le chemin attendu même si le fichier est vide ou absent :
            # l'en-tête de session est écrit dès _activer_log_claude(), donc le
            # fichier devrait toujours exister. S'il est absent, l'interface
            # affichera un message d'avertissement.
            log_ollama_path_out = (
                self.output_dir / f"{source_stem_r}_ollama.jsonl"
            )

        etat = 'arretee' if self._est_annule() else 'terminee'
        if etat == 'terminee':
            self._ecrire_statistiques(ocr_results)
        resume = self._resume_conversion(ocr_results, ok)
        chemin_points = self._ecrire_points(dispo_excel, excel_path, etat, resume)
        self._emettre(ev.FIN, total=ok, etat=etat, points=chemin_points)
        return {
            'tableaux':    ok,
            'total':       len(ocr_results) + len(word_results),
            'excel':       excel_path,
            'log':         log_path_out,
            'log_ollama':  log_ollama_path_out,
        }

    def _ecrire_statistiques(self, ocr_results: List[Dict]) -> None:
        """Ajoute une ligne de statistiques de lecture (moteur, modèle, pages lues, tokens,
        secondes) au fichier central — pour affiner l'estimation. Ne fait JAMAIS échouer la
        conversion ; rien n'est écrit si aucune page n'a été lue par un moteur payant."""
        try:
            entree = sortie = pages = 0
            modele = ''
            for resultat in ocr_results or []:
                usage = resultat.get('api_usage')
                if not usage:
                    continue
                pages += 1
                entree += usage.get('input_tokens', 0) or 0
                sortie += usage.get('output_tokens', 0) or 0
                modele = usage.get('model') or modele
            if pages <= 0:
                return
            ligne = {
                'ts': datetime.now().isoformat(timespec='seconds'),
                'moteur': getattr(Config, 'OCR_MODE', '').lower(),
                'modele': modele,
                'pages_lues': pages,
                'tokens_entree': entree,
                'tokens_sortie': sortie,
                'secondes': round(time.monotonic() - self._t0, 1),
            }
            chemin = Path(Config.ESTIMATION_STATS_FICHIER)
            chemin.parent.mkdir(parents=True, exist_ok=True)
            with open(chemin, 'a', encoding='utf-8') as f:
                f.write(json.dumps(ligne, ensure_ascii=False) + '\n')
        except Exception as exc:
            self._log(f"  ⚠ statistiques de lecture non écrites : {exc}")

    def _resume_conversion(self, ocr_results, tableaux) -> Optional[dict]:
        """Chiffres de fin de conversion pour l'enveloppe du points.json ; ne lève jamais."""
        try:
            import resume_termine
            return resume_termine.construire_resume(
                self.word_file.name, ocr_results, tableaux,
                round(time.monotonic() - self._t0, 1))
        except Exception as exc:
            self._log(f"  ⚠ résumé de conversion non calculé : {exc}")
            return None

    def _ecrire_points(self, dispo, excel_path, etat, resume=None) -> Optional[str]:
        """Écrit <nom>_points.json (points à relire : cellules colorées + pages signalées) à
        côté de l'Excel, sur terminee comme sur arretee (points des pages déjà lues). Toute la
        collecte est dans points_relire ; ne fait JAMAIS échouer la conversion."""
        try:
            if not dispo:
                return None
            import openpyxl
            import points_relire
            from cache_lectures import empreinte_fichier
            ws = openpyxl.load_workbook(str(excel_path))[dispo.get('feuille', 'Borniers')]
            try:
                empreinte = empreinte_fichier(self.word_file) if self.word_file.is_file() else ''
            except Exception:
                empreinte = ''
            objet = points_relire.construire(
                dispo['valides'], ws, debuts=dispo.get('debuts'),
                document=self.word_file.stem, empreinte=empreinte, excel=str(excel_path),
                type_doc=getattr(self.template, 'name', ''), modele=Config.CLAUDE_OCR_MODEL,
                arrete=(etat == 'arretee'), source=str(self.word_file), resume=resume)
            chemin = excel_path.with_name(f"{excel_path.stem}_points.json")
            points_relire.ecrire(objet, chemin)
            self._log(f"  points à relire : {len(objet['points'])} dans {chemin.name}")
            return str(chemin)
        except Exception as exc:
            self._log(f"  ⚠ points à relire non écrits : {exc}")
            return None

    # ── Extraction PDF → images → OCR vision ─────────────────────────

    def _extraire_pdf_comme_images(self) -> Tuple[List[Dict], object]:
        """
        Rastérise chaque page du PDF en image PNG et les traite via le moteur
        OCR vision configuré (claude / ollama / hybrid).

        Utilisé à la place de _extraire_depuis_pdf() quand la couche texte
        du PDF est absente ou de mauvaise qualité.
        """
        try:
            import fitz  # PyMuPDF
        except ImportError:
            raise RuntimeError(
                "PyMuPDF (fitz) n'est pas installé.\n"
                "Installez-le avec : pip install pymupdf"
            )

        from pdf_extractor import SCAN, VECTORIEL, VIDE, PdfTableExtractor, diagnostiquer_page

        ocr_mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()
        routage = getattr(Config, 'PDF_ROUTAGE_VECTORIEL', False)
        self._log(
            f"Étape 1 — {'Routage par page' if routage else 'Rastérisation'} du PDF "
            f"({ocr_mode}) : {self.word_file.name}…"
        )
        self._progress(0.03, "Rastérisation du PDF en images…")

        images_dir = dossier_travail(self.word_file, 'images_pdf')
        if routage:
            # _extraire_avec_progres relit toutes les images du dossier : celles
            # d'un passage précédent renverraient des pages vectorielles en vision.
            for ancienne in images_dir.glob('page_*.png'):
                ancienne.unlink()

        lecteur_grille = PdfTableExtractor(self.template)
        par_page: Dict[int, Dict] = {}
        pages_image: List[int] = []

        doc = fitz.open(str(self.word_file))
        total_pages = len(doc)

        for i, page in enumerate(doc, 1):
            if self._est_annule():
                self._log(f"  ⏹ Rastérisation arrêtée — {i}/{total_pages} pages traitées.")
                break
            diagnostic = diagnostiquer_page(page) if routage else {'nature': SCAN}
            nature = diagnostic['nature']
            if routage:
                self._journaliser_routage(i, total_pages, diagnostic)
            if nature == VECTORIEL:
                par_page[i] = lecteur_grille.extract_page_grille(page, i - 1)
            elif nature == VIDE:
                vide = lecteur_grille._fail(i - 1)
                vide['detection_method'] = 'pdf-vide'
                par_page[i] = vide
            else:
                try:
                    # Matrix(3, 3) ≈ 216 DPI — bon compromis qualité / taille
                    pix = page.get_pixmap(matrix=fitz.Matrix(3, 3))
                    pix.save(str(images_dir / f"page_{i:03d}.png"))
                    pages_image.append(i)
                except Exception as e:
                    self._log(f"  ⚠ Rastérisation page {i} ignorée : {e}")
            pct = 0.03 + (i / total_pages) * 0.22   # 3 % → 25 %
            self._progress(pct, f"Rastérisation {i}/{total_pages}…")

        doc.close()
        if routage:
            n_grille = sum(
                1 for r in par_page.values() if r.get('detection_method') == 'pdf-grille'
            )
            self._log(
                f"  → {n_grille} page(s) lue(s) en couche texte, "
                f"{len(pages_image)} page(s) à relire par OCR, "
                f"{len(par_page) - n_grille} page(s) ignorée(s)."
            )
        self._log(
            f"  → {len(pages_image)} / {total_pages} pages rastérisées : {images_dir}"
        )
        self._progress(0.25, f"{len(pages_image)} pages rastérisées.")

        extractor = None
        if pages_image:
            self._log(
                f"Étape 2 — OCR ({self.template.name}) sur chaque page…"
            )
            self._progress(0.28, "OCR en cours…")
            # Tesseract lit les pages (positions d'origine) pendant que le moteur vision
            # les lit : une page Tesseract (1 à 4 s) est plus courte qu'une page Claude.
            lectures = self._lancer_lectures_tesseract(pages_image)
            self._activer_log_claude()
            try:
                results_ocr, extractor = self._extraire_avec_progres(
                    images_dir, len(pages_image)
                )
            except ConnexionPerdue:
                raise                      # message propre, pages déjà lues gardées
            except Exception as exc:
                raise RuntimeError(f"OCR échoué : {exc}") from exc
            # Même ordre que _extraire_avec_progres : images triées par numéro de page.
            par_page.update(zip(pages_image, results_ocr))
            self._placer_positions_originales(pages_image, results_ocr, lectures)
            page_de = {id(r): p for p, r in zip(pages_image, results_ocr)}
            for a_valider in self._a_valider:
                a_valider['page_pdf'] = page_de.get(id(a_valider['result']))

        if self._on_validation is not None:
            # Pages lues en couche texte : présentées aussi, sans relecture (texte exact).
            self._a_valider += [{'result': r, 'image': lambda: '', 'relire': None,
                                 'moteur': 'couche texte', 'page_pdf': None}
                                for i, r in par_page.items()
                                if i not in pages_image and r.get('success')]

        for i, r in par_page.items():
            r['_page_pdf'] = i
        results = [par_page[i] for i in sorted(par_page)]
        # generer_excel a besoin d'un extracteur même si aucune page n'est
        # passée par l'OCR ; PdfTableExtractor délègue la mise en forme.
        return results, extractor or lecteur_grille

    # ── Nombre de lignes visibles (compte_lignes.py) ──────────────────

    def _verifier_moteurs(self) -> None:
        """Moteurs absents dits une fois, clairement, avant de lire la première page."""
        mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()
        if mode == 'docling':
            from docling_ocr import docling_disponible, message_docling_absent
            if not docling_disponible():
                raise RuntimeError(message_docling_absent())
        if Config.TESSERACT_TROUVE:
            return
        cherches = ', '.join([Config.TESSERACT_PATH, *Config.TESSERACT_CHEMINS_HABITUELS])
        message = (f"Tesseract OCR introuvable (cherché : {cherches}, et le PATH) : installez "
                   f"Tesseract OCR ou indiquez son chemin dans la variable TESSERACT_PATH")
        # Pas d'arrêt : un PDF vectoriel se lit sans Tesseract ; les pages qui en ont besoin
        # (scans) échouent ensuite une par une, ce message dit pourquoi.
        self._log(f"  ⚠ {message} ; pages scannées non lisibles en mode Tesseract, positions "
                  f"d'origine et contrôles des pages scannées impossibles")

    def _lancer_compte_lignes(self):
        """Compteur de lignes de toutes les pages du PDF dans un fil à part (comme Tesseract)."""
        from concurrent.futures import ThreadPoolExecutor
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='lignes')
        future = executor.submit(self._compter_lignes_pdf)
        executor.shutdown(wait=False)
        return future

    def _compter_lignes_pdf(self) -> Dict[int, Dict]:
        """{page du PDF: visibles, raison, pas, durée} ; une erreur de page n'arrête rien.

        Fil secondaire : rien au journal ici, le bilan est écrit par _controle_lignes.
        """
        import time
        from statistics import median

        import fitz
        import numpy as np
        from PIL import Image

        from cache_lectures import empreinte_fichier
        from compte_lignes import compter_lignes, lignes_couche_texte
        from pdf_extractor import (VECTORIEL, VIDE, diagnostiquer_page, mots_visibles,
                                   zone_tableau_texte)
        from positions_scan import dpi_de_rendu, pas_initial
        comptes: Dict[int, Dict] = {}
        empreinte = empreinte_fichier(self.word_file)
        with fitz.open(str(self.word_file)) as doc:
            for numero, page in enumerate(doc, 1):
                if self._est_annule():
                    break
                debut = time.monotonic()
                try:
                    nature = diagnostiquer_page(page)['nature']
                    if nature == VIDE:
                        continue
                    dpi = dpi_de_rendu(page.rect.width, page.rect.height)
                    pix = page.get_pixmap(dpi=dpi)
                    gris = np.array(Image.frombytes('RGB', (pix.width, pix.height),
                                                    pix.samples).convert('L'))
                    mots = mots_visibles(page) if nature == VECTORIEL else []
                    if nature == VECTORIEL:
                        largeurs = [(m[2] - m[0]) / len(m[4]) for m in mots
                                    if len(m[4]) >= 3 and m[4].isalnum()]
                        pas_car = median(largeurs) * dpi / 72 if largeurs else None
                    else:
                        pas_car = pas_initial(self._lecture_tesseract(doc, numero,
                                                                      empreinte).mots)
                    resultat = compter_lignes(gris, pas_car or 0.6 * 50 * max(gris.shape) / 3508)
                    visibles, raison = resultat['lignes'], resultat['raison']
                    # Page vectorielle : la couche texte donne le compte exact de la zone ;
                    # sans cadre (223400PE137, pages TP2), la zone vient du texte même.
                    if nature == VECTORIEL:
                        zone = (tuple(v * 72 / dpi for v in resultat['zone'])
                                if resultat['zone']
                                else zone_tableau_texte(mots, list(self.template.columns)))
                        if zone is not None:
                            visibles, raison = lignes_couche_texte(mots, zone), None
                    comptes[numero] = {'visibles': visibles, 'raison': raison,
                                       'pas': resultat['pas'], 'nature': nature,
                                       'duree': time.monotonic() - debut}
                except Exception as exc:
                    comptes[numero] = {'visibles': None, 'raison': f"erreur : {exc}",
                                       'pas': None, 'nature': None,
                                       'duree': time.monotonic() - debut}
        return comptes

    @staticmethod
    def _lignes_lues(result: Dict) -> int:
        return sum(1 for r in result.get('rows') or [] if r.get('type') == 'section'
                   or (r.get('type') == 'data' and any((c or '').strip()
                                                       for c in r.get('cells') or [])))

    def _controle_lignes(self, resultats: List[Dict]) -> None:
        """Lignes visibles contre lignes lues : journal et fichier de mesure ; alertes de page
        dans A VERIFIER (ordre de validation) pour les pages dont le mode est True.

        Pages vectorielles (CONTROLE_LIGNES_VECTORIEL) : compte exact de la couche texte, tout
        écart est une alerte, sans garde-fou. Scans (CONTROLE_LIGNES) : alerte pour 1 ou 2
        lignes, comptage incertain au-delà, synthèse au-delà de 20 % des pages. Une page dont
        des lignes sont visibles et aucune n'est lue est toujours une alerte, même en ombre.
        """
        import datetime
        import json

        from compte_lignes import decisions
        from pdf_extractor import VECTORIEL
        try:
            comptes = self._compte_lignes.result()
        except Exception as exc:
            self._log(f"  ⚠ nombre de lignes : compteur en échec ({exc})")
            return
        self._comptes_lignes = comptes
        pages = [r for r in resultats if r.get('success') and r.get('_page_pdf') in comptes]
        vectorielles = [r for r in pages if comptes[r['_page_pdf']]['nature'] == VECTORIEL]
        scans = [r for r in pages if r not in vectorielles]
        verdicts: Dict[int, Dict] = {}
        for r in vectorielles:
            visibles, lues = comptes[r['_page_pdf']]['visibles'], self._lignes_lues(r)
            verdicts[id(r)] = ({'type': None, 'message': None}
                               if visibles is None or visibles == lues
                               else {'type': 'alerte',
                                     'message': f"{visibles} lignes visibles, {lues} lues"})
        verdict_scans = decisions([{'visibles': comptes[r['_page_pdf']]['visibles'],
                                    'lues': self._lignes_lues(r)} for r in scans])
        verdicts.update({id(r): d for r, d in zip(scans, verdict_scans['pages'])})
        for r in scans:
            visibles = comptes[r['_page_pdf']]['visibles']
            if visibles and not self._lignes_lues(r):
                # Page entière perdue : jamais un simple « comptage incertain ».
                verdicts[id(r)] = {'type': 'perdue',
                                   'message': f"{visibles} lignes visibles, aucune lue"}
        for genre, groupe, mode in (('pages vectorielles', vectorielles,
                                     Config.CONTROLE_LIGNES_VECTORIEL),
                                    ('scans', scans, Config.CONTROLE_LIGNES)):
            if not groupe or not mode:
                continue
            ombre = mode == 'ombre'
            prefixe = f"nombre de lignes, {genre}{' (mode ombre)' if ombre else ''}"
            impossibles = [r for r in groupe if comptes[r['_page_pdf']]['visibles'] is None]
            types = [verdicts[id(r)]['type'] for r in groupe]
            self._log(f"  {prefixe} : {len(groupe) - len(impossibles)} page(s) comptée(s), "
                      f"{types.count('alerte') + types.count('perdue')} écart(s) en alerte, "
                      f"{types.count('incertain')} comptage(s) incertain(s), "
                      f"{len(impossibles)} impossible(s)")
            if groupe is scans and verdict_scans['synthese']:
                self._log(f"  ℹ {prefixe} : {verdict_scans['synthese']}")
                if not ombre:
                    groupe[0].setdefault('syntheses_lignes', []).append(
                        {'type': 'nombre de lignes', 'message': verdict_scans['synthese']})
            for r in groupe:
                c, d = comptes[r['_page_pdf']], verdicts[id(r)]
                numero = numero_page(r)
                alerte = d['type'] == 'perdue' or (d['type'] == 'alerte' and not ombre)
                if c['visibles'] is None:
                    self._log(f"  ℹ {prefixe} p. {numero} : comptage impossible "
                              f"({c['raison']})")
                elif alerte:
                    self._log(f"  ⚠ p. {numero} : {d['message']}")
                    r.setdefault('a_verifier', []).append({
                        'ligne': None, 'colonne': None, 'type': 'nombre de lignes',
                        'message': d['message'], 'lecture': None, 'lignes': True})
                elif d['type']:
                    self._log(f"  ℹ {prefixe} p. {numero} : {d['message']}")
        mesures = []
        for r in pages:
            c, d = comptes[r['_page_pdf']], verdicts[id(r)]
            mesures.append({'page_pdf': r['_page_pdf'], 'page': numero_page(r),
                            'methode': r.get('detection_method'), 'nature': c['nature'],
                            'visibles': c['visibles'], 'lues': self._lignes_lues(r),
                            'decision': d['type'], 'message': d['message'],
                            'raison': c['raison'], 'pas': c['pas'],
                            'duree_s': round(c['duree'], 2)})
        try:
            dossier = Path(Config.LIGNES_OMBRE_DOSSIER)
            dossier.mkdir(parents=True, exist_ok=True)
            horodatage = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
            fichier = dossier / f"{self.word_file.stem}_{horodatage}.jsonl"
            with open(fichier, 'w', encoding='utf-8') as f:
                for m in mesures:
                    f.write(json.dumps(dict(m, document=self.word_file.name,
                                            synthese=verdict_scans['synthese']),
                                       ensure_ascii=False) + '\n')
            self._log(f"  mesures du nombre de lignes : {fichier}")
        except OSError as exc:
            self._log(f"  ⚠ mesures du nombre de lignes non écrites : {exc}")

    def _controler_qualite(self, resultats: List[Dict]) -> None:
        """Contrôle qualité du document (étape 9) : alertes dans resultat['a_verifier'].

        Relancé après chaque relecture d'une page : les alertes du contrôle précédent sont
        retirées d'abord (les règles comparent les pages entre elles).
        """
        from controle_qualite import NOMS_REGLES, controler_document, fusionner
        for r in resultats:
            if r.get('a_verifier'):
                r['a_verifier'] = [a for a in r['a_verifier'] if not a.get('qualite')]
            r.pop('syntheses_qualite', None)
        if not any(Config.QUALITE_REGLES.values()):
            return
        if self._lexique is None and Config.QUALITE_REGLES.get('coherence'):
            self._lexique = self._charger_lexique()
        alertes = fusionner(controler_document(resultats, self.template.name, self._lexique))
        premiere = next((r for r in resultats if r.get('success')), None)
        for a in alertes:
            type_ = ', '.join(NOMS_REGLES.get(n, n) for n in a['regles'])
            if a['page'] is None:
                self._log(f"  ⚠ contrôle qualité : {a['message']}")
                if premiere is not None:
                    premiere.setdefault('syntheses_qualite', []).append(
                        {'type': type_, 'message': a['message']})
                continue
            r = resultats[a['page']]
            colonnes = r.get('headers') or []
            nom = colonnes[a['colonne']] if a['colonne'] < len(colonnes) else ''
            ou = '' if a['ligne'] is None else f" ligne {a['ligne'] + 1},"
            self._log(f"  ⚠ p. {numero_page(r)}{ou} {nom} : {a['message']}")
            r.setdefault('a_verifier', []).append({
                'ligne': a['ligne'], 'colonne': a['colonne'], 'type': type_,
                'message': a['message'], 'lecture': None, 'qualite': True,
                'proposition': a.get('proposition')})

    def _charger_lexique(self) -> set:
        """Lexique compilé de l'appli + classeurs ajoutés ; illisible : cohérence seule."""
        from config import chemin_ressource
        from lexique_reference import lexique_complet
        try:
            lexique, bilan = lexique_complet(
                chemin_ressource(Config.QUALITE_LEXIQUE_COMPILE),
                Path(Config.QUALITE_LEXIQUE_DOSSIER), Config.QUALITE_LEXIQUE_REFERENCE,
                Config.QUALITE_LEXIQUE_FEUILLE)
        except Exception as exc:
            self._log(f"  ⚠ lexique de référence illisible : {exc} ; contrôle de cohérence "
                      f"sur le document seul")
            return set()
        if lexique:
            self._log(f"  lexique de référence : {bilan}")
        else:
            self._log(f"  lexique de référence absent ou vide ({bilan}) : contrôle de "
                      f"cohérence sur le document seul")
        return lexique

    def _valider_document(self, resultats: List[Dict]) -> None:
        """Validation interactive : pages à alertes d'abord (les plus nombreuses en tête),
        puis les autres dans l'ordre du document ; relecture possible page par page."""
        if self._on_validation is None or not self._a_valider:
            return
        ordre = {id(r): i for i, r in enumerate(resultats)}
        a_valider = sorted(self._a_valider, key=lambda v: (
            -nombre_alertes(v['result']), -taux_divergence(v['result']),
            ordre.get(id(v['result']), 0)))
        total = len(a_valider)
        avec = sum(1 for v in a_valider if nombre_alertes(v['result']))
        self._log(f"Validation : {total} page(s), dont {avec} avec alertes, présentées "
                  f"d'abord.")
        for rang, v in enumerate(a_valider, 1):
            if self._est_annule():
                break
            self._progress(0.65 + 0.02 * rang / total, f"Validation {rang}/{total}…")
            self._valider_page(rang, total, v, resultats)

    def _valider_page(self, rang: int, total: int, v: Dict, resultats: List[Dict]) -> None:
        """Boucle de validation d'une page : accepter, ou relire avec un commentaire."""
        result = v['result']
        image = v['image']() if v['relire'] is not None else ''
        attempt = 1
        while True:
            result['_attempt'] = attempt
            response = self._on_validation(rang, total, result, image)
            if not (isinstance(response, tuple) and len(response) == 2
                    and response[0] == 'retry' and image):
                if response and not isinstance(response, tuple):
                    result['user_comment'] = response
                # Rien n'est appris dans data_dictionary.json : il apprenait les valeurs lues,
                # fausses comprises ; le fichier reste figé, dans l'état mesuré (lexique à part).
                return
            attempt += 1
            self._log(f"  ↺ Tentative #{attempt} [{v['moteur']}] — feedback : "
                      f"« {response[1][:60]} »")
            new_r = v['relire'](image, response[1])
            if not new_r.get('success'):
                err = new_r.get('error', 'erreur inconnue')
                self._log(f"    ✗ Re-tentative échouée : {err}")
                result['_retry_error'] = err
                continue
            # Les alertes et positions de l'ancienne lecture ne valent plus pour la nouvelle.
            for cle in ('a_verifier', 'controle_page', '_retry_error'):
                result.pop(cle, None)
            result.update(new_r)
            if v['page_pdf'] is not None:
                self._placer_positions_originales([v['page_pdf']], [result])
            self._alerte_lignes_relue(result)
            self._controler_qualite(resultats)

    def _alerte_lignes_relue(self, result: Dict) -> None:
        """Page relue : son alerte de nombre de lignes refaite avec la nouvelle lecture."""
        from compte_lignes import decision_page
        compte = self._comptes_lignes.get(result.get('_page_pdf'))
        if compte is None:
            return
        lues = self._lignes_lues(result)
        # Décision de la page seule : le garde-fou des 20 % porte sur le document entier.
        d = decision_page(compte['visibles'], lues)
        if compte['visibles'] and not lues:
            d = {'type': 'alerte', 'message': f"{compte['visibles']} lignes visibles, aucune lue"}
        elif Config.CONTROLE_LIGNES is not True:
            return
        if d['type'] == 'alerte':
            result.setdefault('a_verifier', []).append({
                'ligne': None, 'colonne': None, 'type': 'nombre de lignes',
                'message': d['message'], 'lecture': None, 'lignes': True})

    def _image_page_pdf(self, page: int, result: Dict, quiet: bool = False) -> str:
        """Image de la page pour la relecture : celle du moteur, sinon rendue depuis le PDF."""
        chemin = result.get('image_path_fichier') or ''
        if chemin and Path(chemin).exists():
            return chemin
        try:
            import fitz
            with fitz.open(str(self.word_file)) as doc:
                if not 0 < page <= len(doc):
                    return ''
                image = dossier_travail(self.word_file, 'relecture') / f"page_{page}.png"
                doc[page - 1].get_pixmap(matrix=fitz.Matrix(2, 2)).save(str(image))
            if not quiet:
                self._log(f"  → Image PDF rendue pour retry : {image.name}")
            return str(image)
        except Exception as exc:
            self._log(f"  ⚠ Rendu image PDF impossible : {exc}")
            return ''

    def _lancer_lectures_tesseract(self, pages: List[int]):
        """Lectures Tesseract des pages dans un fil à part ; Future, ou None sans positions."""
        if not getattr(Config, 'POSITIONS_ORIGINALES', False) or not pages:
            return None
        from concurrent.futures import ThreadPoolExecutor
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='tesseract')
        lectures = executor.submit(self._lire_pages_tesseract, list(pages))
        executor.shutdown(wait=False)
        return lectures

    def _lire_pages_tesseract(self, pages: List[int]) -> Dict[int, str]:
        """Lit les pages (mémoire, cache ou OCR) ; erreurs par page, journalisées au placement."""
        import fitz

        from cache_lectures import empreinte_fichier
        erreurs: Dict[int, str] = {}
        empreinte = empreinte_fichier(self.word_file)
        with fitz.open(str(self.word_file)) as doc:
            for page in pages:
                if self._est_annule():
                    break
                try:
                    self._lecture_tesseract(doc, page, empreinte)
                except Exception as exc:
                    erreurs[page] = str(exc)
        return erreurs

    def _placer_positions_originales(self, pages: List[int], resultats: List[Dict],
                                     lectures=None) -> None:
        """Positions d'origine des mots lus sur les pages scannées (Tesseract en cache)."""
        if not getattr(Config, 'POSITIONS_ORIGINALES', False) or not pages:
            return
        erreurs = lectures.result() if lectures is not None else {}
        import time

        import fitz

        from cache_lectures import empreinte_fichier
        from controle_conservation import analyser_page, texte_ligne
        from positions_scan import placer_page
        colonnes = list(self.template.columns)
        empreinte = empreinte_fichier(self.word_file)
        with fitz.open(str(self.word_file)) as doc:
            for page, resultat in zip(pages, resultats):
                if self._est_annule() or not resultat.get('success'):
                    continue
                if page in erreurs:
                    self._log(f"  ⚠ positions d'origine p. {page} non recalculées : "
                              f"{erreurs[page]}")
                    continue
                debut = time.monotonic()
                try:
                    lecture = self._lecture_tesseract(doc, page, empreinte)
                    rows, bilan = placer_page(resultat.get('rows', []), colonnes, lecture)
                    analyse = analyser_page(rows, colonnes, lecture)
                except Exception as exc:
                    self._log(f"  ⚠ positions d'origine p. {page} non recalculées : {exc}")
                    continue
                if bilan['raison']:
                    self._log(f"  positions d'origine p. {page} non recalculées : "
                              f"{bilan['raison']}")
                    continue
                resultat['rows'] = rows
                self._attacher_zones(resultat, lecture, colonnes)
                self._emettre_page_zones(page, resultat, lecture)
                taux = ('non mesurable' if analyse['taux'] is None
                        else f"{analyse['taux']:.0%}".replace('%', ' %'))
                self._log(
                    f"  positions d'origine p. {page} : {bilan['exacts']} mot(s) au jumeau "
                    f"exact, {bilan['par_rang']} par rang, {bilan['sans_jumeau']} sans jumeau, "
                    f"{len(bilan['deplaces'])} déplacé(s), {bilan['lignes_sans_partenaire']} "
                    f"ligne(s) non lue(s) par Tesseract, divergence Claude / Tesseract {taux} "
                    f"({time.monotonic() - debut:.1f} s)"
                )
                if analyse['taux'] is not None:
                    resultat['controle_page'] = {
                        'taux': analyse['taux'], 'degradee': analyse['degradee'],
                        'controle_impossible': analyse['controle_impossible']}
                if analyse['degradee']:
                    # Information de page, pas une alerte de cellule (ℹ, pas ⚠) ; une seule
                    # ligne par page, contrôle de conservation compris.
                    suite = (" ; contrôle de conservation impossible"
                             if analyse['controle_impossible'] else "")
                    self._log(f"  ℹ p. {page} : scan dégradé (divergence {taux}) : "
                              f"à relire en priorité{suite}")
                self._alertes_conservation(page, resultat, colonnes, analyse, texte_ligne)
                for d in bilan['deplaces']:
                    self._log(f"    p. {page} ligne {d['ligne']} : « {d['mot']} » passé de "
                              f"{d['de']} à {d['vers']} (lu dans {d['vers']} sur le scan)")

    def _alertes_conservation(self, page: int, resultat: Dict, colonnes: List[str],
                              analyse: Dict, texte_ligne) -> None:
        """Alertes de conservation au journal (⚠) et dans resultat['a_verifier'] (Excel)."""
        rows = resultat.get('rows', [])
        entrees = resultat.setdefault('a_verifier', [])
        for o in analyse['omissions']:
            message = (f"élément peut-être omis : Tesseract lit « {o['lecture']} » "
                       f"(confiance {o['confiance']}) ; la valeur lue par Claude est gardée")
            self._log(f"  ⚠ p. {page} ligne {o['ligne'] + 1}, {colonnes[o['colonne']]} : "
                      f"{message}")
            entrees.append({'ligne': o['ligne'], 'colonne': o['colonne'],
                            'type': 'élément peut-être omis', 'message': message,
                            'lecture': o['lecture']})
        for m in analyse['lignes_manquantes']:
            message = (f"ligne peut-être manquante entre « {texte_ligne(rows, m['avant'])} » "
                       f"et « {texte_ligne(rows, m['apres'])} »")
            self._log(f"  ⚠ p. {page} : {message}, Tesseract lit « {m['lecture']} »")
            # Aucune ligne n'est inventée : l'alerte est posée sur la ligne qui suit le trou.
            suivante = m['apres'] if m['apres'] is not None else m['avant']
            entrees.append({'ligne': suivante, 'colonne': 0,
                            'type': 'ligne peut-être manquante', 'message': message,
                            'lecture': m['lecture']})

    def _lecture_tesseract(self, doc, page: int, empreinte: str):
        """Lecture Tesseract de la page : en mémoire, sinon dans le cache de l'appli, sinon OCR."""
        with self._verrou_tesseract:
            return self._lecture_tesseract_seule(doc, page, empreinte)

    def _lecture_tesseract_seule(self, doc, page: int, empreinte: str):
        import cache_lectures
        from positions_scan import LecturePage, lire_page
        if page in self._lectures_tesseract:
            return self._lectures_tesseract[page]
        gardee = cache_lectures.lire(empreinte, page)
        if gardee is not None:
            lecture = LecturePage.depuis_dict(gardee)
        else:
            lecture = lire_page(doc[page - 1])
            try:
                cache_lectures.ecrire(empreinte, page, lecture.vers_dict())
            except OSError as exc:
                # Disque plein ou dossier interdit : la lecture reste en mémoire pour
                # cette conversion, la conversion continue.
                self._log(f"  ⚠ lecture Tesseract p. {page} non gardée en cache : {exc}")
        self._lectures_tesseract[page] = lecture
        return lecture

    # ── Extraction depuis PDF (couche texte vectorielle) ──────────────

    def _extraire_depuis_pdf(self) -> Tuple[List[Dict], object]:
        """Extrait les tableaux depuis la couche texte vectorielle du PDF."""
        from pdf_extractor import PdfTableExtractor, is_pymupdf_available

        if not is_pymupdf_available():
            raise RuntimeError(
                "PyMuPDF (fitz) n'est pas installé.\n"
                "Installez-le avec : pip install pymupdf"
            )

        self._log("Étape 1 — Extraction des tableaux depuis le PDF…")
        self._progress(0.05, "Lecture du PDF…")

        pdf_ext = PdfTableExtractor(template=self.template)
        self._activer_log_claude()

        # Extracteur de re-tentatives sur image (pages PDF avec OCR de repli).
        # On choisit le même moteur que la conversion principale pour que le
        # feedback atteigne l'API choisie par l'utilisateur.
        _ocr_mode_pdf = getattr(Config, 'OCR_MODE', 'tesseract').lower()
        if _ocr_mode_pdf == 'claude':
            from claude_ocr import ClaudeVisionExtractor
            _retry_extractor = ClaudeVisionExtractor(self.template)
        elif _ocr_mode_pdf == 'docling':
            from docling_ocr import DoclingExtractor
            _retry_extractor = DoclingExtractor(self.template)
        elif _ocr_mode_pdf == 'ollama':
            from ollama_ocr import OllamaVisionExtractor
            _retry_extractor = OllamaVisionExtractor(self.template)
        elif _ocr_mode_pdf == 'hybrid':
            from hybrid_ocr import HybridVisionExtractor
            _retry_extractor = HybridVisionExtractor(self.template)
        elif _ocr_mode_pdf == 'agent':
            from agent_ocr import AgentVisionExtractor
            _retry_extractor = AgentVisionExtractor(self.template)
        else:
            _retry_extractor = BornierTableExtractor(
                tesseract_path=Config.TESSERACT_PATH,
                language=Config.OCR_LANGUAGE,
                template=self.template,
            )
        _retry_label = {
            'claude':  'Claude Vision',
            'docling': 'Docling',
            'ollama':  'Ollama Vision',
            'hybrid':  'Hybride (Ollama+Claude)',
        }.get(_ocr_mode_pdf, 'Tesseract')

        def _page_callback(done: int, total: int, result: dict) -> None:
            result['_page_pdf'] = done
            if 'routage' in result:
                self._journaliser_routage(done, total, result['routage'])
            pct = 0.05 + (done / total) * 0.55   # 5 % → 60 %
            rows = sum(1 for r in result.get('rows', []) if r.get('type') == 'data')
            ok_flag = f"{rows} lignes" if result.get('success') else "vide"
            method = result.get('detection_method', '')
            engine = "Claude" if 'claude' in method else (
                "OCR" if 'ocr' in method else "PDF")
            self._progress(pct, f"Page {done}/{total} [{engine}] — {ok_flag}")
            if done % 10 == 0 or not result.get('success'):
                self._log(f"  Page {done}/{total} [{engine}] : {ok_flag}")

            # Validation interactive : après lecture et contrôle du document entier.
            if self._on_validation is not None and result.get('success'):
                self._a_valider.append({
                    'result': result,
                    'image': lambda page=done, r=result: self._image_page_pdf(page, r),
                    'relire': lambda image, feedback: _retry_extractor.extract(
                        Path(image), feedback=feedback),
                    'moteur': _retry_label, 'page_pdf': None})
            # Événement de page (phase 1A) : comme en mode vision, pour que l'écran d'attente
            # distingue « lecture page n / total » de l'analyse (le mode Tesseract n'en émettait
            # aucun → l'écran restait figé).
            self._emettre(ev.PAGE_LUE, page=done, rang=done, total=total, lignes=rows,
                          image=result.get('image_path_fichier') or None,
                          cellules=_cellules_donnees(result))

        def _page_debut(num: int, total: int) -> None:
            # Comportement A : image de la page dès le début de lecture, mais uniquement si une
            # interface écoute (rendu d'aperçu : jamais en ligne de commande / campagne).
            image = self._image_page_pdf(num, {}, quiet=True) or None if self._a_apercu() else None
            self._emettre(ev.PAGE_DEBUT, page=num, rang=num, total=total, image=image)

        results, extractor = pdf_ext.extract_all(
            self.word_file, on_page_done=_page_callback, cancel_check=self._est_annule,
            on_page_start=_page_debut,
        )

        ok = sum(1 for r in results if r.get('success'))
        total = len(results)
        self._log(f"  → {ok} / {total} pages avec tableaux reconnus.")
        self._progress(0.60, f"PDF lu : {ok}/{total} pages.")

        # Remonter l'erreur du premier échec dans le journal UI
        if ok == 0 and total > 0:
            first_err = next(
                (r.get('error') for r in results if r.get('error')), None
            )
            if first_err:
                self._log(f"  ✗ Erreur OCR : {first_err}")

        return results, extractor

    # ── Helpers communs ───────────────────────────────────────────────

    def _activer_log_claude(self) -> None:
        """Active les journaux JSONL selon le mode OCR."""
        import importlib

        mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()
        source_stem = (
            self.word_file.stem if self.word_file.is_file() else self.word_file.name
        )

        # Journal Claude (modes claude et hybrid)
        try:
            import claude_ocr
            importlib.reload(claude_ocr)   # toujours la version disque
            if mode in ('claude', 'hybrid', 'agent'):
                log_path = self.output_dir / f"{source_stem}_claude.jsonl"
                claude_ocr.set_api_log_path(log_path)
                self._log(f"  Journal Claude : {log_path.name}")
                self._log(
                    "  (conservez ce fichier pour régénérer l'Excel sans appel API)"
                )
            else:
                claude_ocr.set_api_log_path(None)
        except Exception as e:
            self._log(f"  ⚠ Journal Claude non activé : {e}")

        # Journal Ollama (modes ollama et hybrid)
        try:
            import ollama_ocr
            importlib.reload(ollama_ocr)   # toujours la version disque
            if mode in ('ollama', 'hybrid'):
                log_path = self.output_dir / f"{source_stem}_ollama.jsonl"
                ollama_ocr.set_ollama_log_path(log_path)
                self._log(f"  Journal Ollama  : {log_path}")
                # En-tête de session : écrit immédiatement dans le fichier
                # pour que celui-ci existe dès le début de la conversion.
                ollama_ocr.write_ollama_session(
                    source_file=str(self.word_file),
                    output_dir=str(self.output_dir),
                    ocr_mode=mode,
                    template_columns=list(self.template.columns),
                )
            else:
                ollama_ocr.set_ollama_log_path(None)
        except Exception as e:
            if mode in ('ollama', 'hybrid'):
                self._log(f"  ⚠ Journal Ollama non activé : {e}")

    # ── Extraction depuis log JSONL (replay sans API) ─────────────────

    def _extraire_depuis_log(self) -> Tuple[List[Dict], object]:
        """Rejoue un journal claude_api_log.jsonl sans appeler l'API."""
        from claude_ocr import LogReplayer

        self._log(f"Étape 1 — Relecture du journal : {self.word_file.name}…")
        self._progress(0.05, "Lecture du journal…")

        replayer = LogReplayer(self.word_file, self.template)
        results = replayer.replay_all()

        ok = sum(1 for r in results if r.get('success'))
        total = len(results)
        self._log(f"  → {ok} / {total} pages relues depuis le journal.")
        self._progress(0.65, f"Journal relu : {ok}/{total} pages.")

        extractor = BornierTableExtractor(
            tesseract_path=Config.TESSERACT_PATH,
            language=Config.OCR_LANGUAGE,
            template=self.template,
        )
        return results, extractor

    # ── Extraction depuis dossier d'images ────────────────────────────

    def _extraire_depuis_images(self) -> Tuple[List[Dict], object]:
        """Traite directement un dossier d'images (sans Word ni PDF)."""
        images_dir = self.word_file   # ici word_file pointe vers un dossier

        self._log(f"Étape 1 — Dossier d'images : {images_dir.name}…")
        self._progress(0.25, "Traitement des images…")

        self._activer_log_claude()

        try:
            results, extractor = self._extraire_avec_progres(images_dir, 0)
        except ConnexionPerdue:
            raise
        except Exception as exc:
            raise RuntimeError(f"OCR échoué : {exc}") from exc

        if not results:
            raise RuntimeError(
                "Aucune image trouvée dans le dossier.\n"
                "Vérifiez que le dossier contient des fichiers .jpg, .png ou .bmp."
            )
        return results, extractor

    # ── Extraction depuis Word (images + OCR) ─────────────────────────

    def _extraire_depuis_word(self) -> Tuple[int, List[Dict], BornierTableExtractor]:
        """Extrait les images du Word et les traite par OCR."""
        self._log("Étape 1 — Extraction des images depuis le fichier Word…")
        self._progress(0.02, "Extraction des images…")

        try:
            img_extractor = ImageExtractor(str(self.word_file))
            storage = ImageStorage('images_borniers')
            images_dir = storage.create_output_folder(
                base_path=str(dossier_travail(self.word_file))
            )
            raw_images = img_extractor.extract_images()
            saved, total_images = 0, len(raw_images)
            for idx, (data, ext) in enumerate(raw_images, 1):
                try:
                    storage.save_image(data, idx, ext)
                    saved += 1
                except Exception as e:
                    self._log(f"  ⚠ Image {idx} ignorée : {e}")
        except Exception as exc:
            raise RuntimeError(f"Extraction des images échouée : {exc}") from exc

        self._log(f"  → {saved} / {total_images} images extraites dans :")
        self._log(f"     {images_dir}")

        if saved == 0:
            raise RuntimeError(
                "Aucune image extraite — vérifiez que le fichier Word "
                "contient des images."
            )

        self._progress(0.25, f"{saved} images extraites.")
        self._log(f"Étape 2 — OCR ({self.template.name}) sur chaque image…")
        self._progress(0.28, "OCR en cours…")
        self._activer_log_claude()

        try:
            ocr_results, extractor = self._extraire_avec_progres(images_dir, saved)
        except ConnexionPerdue:
            raise
        except Exception as exc:
            raise RuntimeError(f"OCR échoué : {exc}") from exc

        if not ocr_results:
            raise RuntimeError("Aucun résultat OCR — impossible de continuer.")

        return saved, ocr_results, extractor

    # ── OCR avec progression ──────────────────────────────────────────

    def _annoncer_reprise(self, vision_extractor, images) -> None:
        """Compte sans appel les pages déjà en cache et l'écrit au journal (reprise)."""
        if (not getattr(Config, 'CLAUDE_CACHE_LECTURES', False)
                or getattr(Config, 'CLAUDE_FORCER_RELECTURE', False)
                or not hasattr(vision_extractor, 'cle_cache')):
            return
        try:
            import cache_claude
            deja = sum(1 for img in images
                       if (c := vision_extractor.cle_cache(img)) and cache_claude.existe(c))
        except Exception:
            return
        if deja:
            self._log(f"  reprise : {deja} page(s) servie(s) par le cache "
                      "(ni relues ni repayées).")

    def _lire_en_lot(self, vision_extractor, images) -> Dict[str, dict]:
        """Lit en lot(s) (Message Batches API, −50 %) les pages Claude pas en cache.

        Pages déjà en cache retirées du lot (lues ensuite par le cache, 0 token) ; si
        toutes y sont, aucun lot n'est créé. Pages en erreur / expirées / annulées ou
        arrêt rendues en `repli_normal` : la boucle les relit en appel normal. L'attente
        du lot se fait sur le fil de travail (l'UI sonde la file, jamais figée) ; le
        bouton d'arrêt (cancel_event → _est_annule) annule le lot.
        """
        if not hasattr(vision_extractor, '_construire_requete'):
            return {}      # garde-fou : moteur sans mode lot (jamais atteint en mode claude)
        a_lire = list(images)
        if (getattr(Config, 'CLAUDE_CACHE_LECTURES', False)
                and not getattr(Config, 'CLAUDE_FORCER_RELECTURE', False)
                and hasattr(vision_extractor, 'cle_cache')):
            import cache_claude
            a_lire = [img for img in images
                      if not ((c := vision_extractor.cle_cache(img)) and cache_claude.existe(c))]
        if not a_lire:
            self._log("  Mode lot : toutes les pages sont déjà en cache — aucun lot créé.")
            return {}
        from claude_lot import LecteurLot
        self._log(f"  Mode lot : {len(a_lire)} page(s) à lire par lot (−50 %), en attente…")
        lecteur = LecteurLot(
            vision_extractor,
            on_log=lambda m, niveau='info': self._log(m),
            doit_arreter=self._est_annule,
            on_evenement=self._on_evenement,
        )
        from cache_lectures import empreinte_fichier
        try:
            empreinte = empreinte_fichier(self.word_file)
        except Exception:
            empreinte = None
        return lecteur.lire(a_lire, self.output_dir, empreinte=empreinte)

    def _extraire_avec_progres(
        self, images_dir: Path, total_hint: int
    ) -> Tuple[List[Dict], BornierTableExtractor]:
        """Lance l'OCR image par image en signalant la progression.

        Routage selon Config.OCR_MODE :
          "tesseract" — BornierTableExtractor (corrections + re-OCR colonne activés)
          "claude"    — ClaudeVisionExtractor (positionnement pipe, pas de correction)
          "docling"   — DoclingExtractor (IA locale IBM, pas de correction)
        """

        extensions = ['.jpg', '.jpeg', '.png', '.bmp']

        def _num(p: Path) -> int:
            nums = re.findall(r'\d+', p.stem)
            return int(nums[0]) if nums else 0

        images = sorted(
            [f for f in images_dir.iterdir()
             if f.is_file() and f.suffix.lower() in extensions],
            key=_num,
        )

        if not images:
            return [], None

        total = len(images)
        ocr_mode = getattr(Config, 'OCR_MODE', 'tesseract').lower()

        # BornierTableExtractor est toujours créé : generer_excel en a besoin
        # pour les informations de template (colonnes, pied de page, etc.).
        extractor = BornierTableExtractor(
            tesseract_path=Config.TESSERACT_PATH,
            language=Config.OCR_LANGUAGE,
            template=self.template,
            on_column_mapping=self._on_column_mapping,
        )

        # Préparer le moteur alternatif si nécessaire
        # on_column_mapping est transmis à TOUS les moteurs : Tesseract s'en
        # sert pour les blocs pixel de l'en-tête, les moteurs vision s'en
        # servent quand leur réponse contient plus de segments pipe que de
        # colonnes template (Claude/Ollama/Agent partagent _parse_pipe_response
        # ; Docling a sa propre détection de structure, hors périmètre ici).
        if ocr_mode == 'claude':
            from claude_ocr import ClaudeVisionExtractor
            vision_extractor = ClaudeVisionExtractor(
                self.template, on_column_mapping=self._on_column_mapping
            )
            self._log(
                f"  Moteur OCR : Claude Vision "
                f"({getattr(Config, 'CLAUDE_OCR_MODEL', '?')}) — "
                "insertion positionnelle, sans correction post-API"
            )
        elif ocr_mode == 'docling':
            from docling_ocr import DoclingExtractor
            vision_extractor = DoclingExtractor(self.template)
            self._log("  Moteur OCR : Docling (IBM Research) — IA locale")
        elif ocr_mode == 'ollama':
            from ollama_ocr import OllamaVisionExtractor
            vision_extractor = OllamaVisionExtractor(
                self.template, on_column_mapping=self._on_column_mapping
            )
            self._log(
                f"  Moteur OCR : Ollama Vision local "
                f"({getattr(Config, 'OLLAMA_MODEL', 'qwen2.5vl:7b')}) — "
                "sans API externe, sans correction post-OCR"
            )
        elif ocr_mode == 'hybrid':
            from hybrid_ocr import HybridVisionExtractor
            vision_extractor = HybridVisionExtractor(
                self.template, on_column_mapping=self._on_column_mapping
            )
            self._log(
                f"  Moteur OCR : Hybride — structure Ollama "
                f"({getattr(Config, 'OLLAMA_MODEL', 'qwen2.5vl:7b')}) + "
                f"valeurs Claude ({getattr(Config, 'CLAUDE_OCR_MODEL', '?')})"
            )
        elif ocr_mode == 'agent':
            from agent_ocr import AgentVisionExtractor
            vision_extractor = AgentVisionExtractor(
                self.template, on_column_mapping=self._on_column_mapping
            )
            _sid = getattr(Config, 'CLAUDE_AGENT_SESSION_ID', '?')
            self._log(
                f"  Moteur OCR : Agent Image Data Extractor "
                f"(session …{_sid[-8:] if _sid else '?'})"
            )
        else:
            vision_extractor = None
            self._log(
                "  Moteur OCR : Tesseract "
                f"(re-OCR par colonne : {getattr(Config, 'OCR_PER_COLUMN', False)})"
            )

        _METHOD_LABEL = {
            'header':        '✓ en-tête reconnu',
            'tatr':          '✓ IA (TATR)',
            'morpho':        '⚠ lignes verticales',
            'weighted':      '⚠ repli pondéré',
            'claude-vision': '✓ Claude Vision',
            'docling':       '✓ Docling',
            'ollama-vision': '✓ Ollama Vision local',
            'hybrid':        '✓ Hybride Ollama+Claude',
            'agent-vision':  '✓ Agent Image Data Extractor',
        }

        # Reprise : annoncer dès le début combien de pages sont déjà en cache (relance d'un
        # document, reprise après coupure) — elles ne seront ni relues ni repayées.
        lot_resultats: Dict[str, dict] = {}
        if vision_extractor is not None:
            self._annoncer_reprise(vision_extractor, images)
            # Mode lot (Claude seul) : lire d'un bloc les pages pas encore en cache (−50 %).
            if ocr_mode == 'claude' and getattr(Config, 'CLAUDE_MODE_LOT', False):
                lot_resultats = self._lire_en_lot(vision_extractor, images)

        results = []
        pages_cache = 0
        self._pages_zones_emises = set()
        for i, img in enumerate(images):
            if self._est_annule():
                self._log(f"  ⏹ Conversion arrêtée — {i}/{total} images traitées.")
                break
            pct = 0.28 + (i / total) * 0.37   # 28 % → 65 %
            self._progress(pct, f"OCR {i + 1}/{total} : {img.name}")
            self._log(f"  OCR {i + 1}/{total} : {img.name}")
            # Comportement A : l'image est déjà rendue (img) → on la joint dès PAGE_DEBUT.
            self._emettre(ev.PAGE_DEBUT, page=_num(img), rang=i + 1, total=total, image=str(img))

            if vision_extractor is not None:
                # Page déjà lue par le lot ; sinon (cache, repli du lot, hors lot) appel normal.
                pre = lot_resultats.get(str(img))
                if pre is not None and not pre.get('repli_normal'):
                    result = pre
                else:
                    result = vision_extractor.extract(img)
            else:
                result = extractor.extract(img)

            # Coupure réseau / API persistante : arrêt propre, pages déjà lues gardées
            # (aucun classeur Excel incomplet n'est écrit pour ce document).
            if result.get('connexion_perdue'):
                raise ConnexionPerdue(
                    f"Connexion perdue à la page {i + 1}. Les pages déjà lues sont gardées : "
                    "relancez la même conversion pour reprendre, elles ne seront ni relues "
                    "ni repayées."
                )

            method = result.get('detection_method', '')
            label = _METHOD_LABEL.get(method, method)
            blur = result.get('blur_pct', 0.0)
            blur_s = f"  flou {blur:.0f}%" if blur > 60 else ""
            self._log(f"    → {label}{blur_s}")
            if result.get('lecture_cache'):
                pages_cache += 1
                self._log("      lecture réutilisée, 0 token")
            else:
                conso = result.get('api_usage')
                if conso:
                    self._log(
                        f"      {conso.get('model', '?')} : {conso.get('input_tokens', 0)} "
                        f"tokens en entrée, {conso.get('output_tokens', 0)} en sortie"
                    )

            # Validation interactive : après lecture et contrôle du document entier.
            if self._on_validation is not None and result.get('success'):
                moteur = vision_extractor if vision_extractor is not None else extractor
                self._a_valider.append({
                    'result': result, 'image': lambda img=img: str(img),
                    'relire': lambda image, feedback, m=moteur: m.extract(
                        Path(image), feedback=feedback),
                    'moteur': ('Claude Vision' if vision_extractor is not None
                               else 'Tesseract'),
                    'page_pdf': None})

            lignes = sum(1 for row in (result.get('rows') or []) if row.get('type') == 'data')
            page_pdf = _num(img)
            # Zones par ligne si la lecture Tesseract de la page est déjà prête (fil à part,
            # sans attente) ; sinon page_zones sera émis au placement des positions.
            zones = self._zones_page(self._lectures_tesseract.get(page_pdf), result)
            if zones:
                self._pages_zones_emises.add(page_pdf)
            self._emettre(
                ev.PAGE_LUE, page=page_pdf, rang=i + 1, total=total, lignes=lignes,
                page_imprimee=numero_page(result),
                bornier=(result.get('metadata') or {}).get('BORNIER'),
                zones=zones, cout=result.get('api_usage'),
                image=result.get('image_path_fichier') or str(img),
                cellules=_cellules_donnees(result))
            results.append(result)

        if pages_cache:
            self._log(f"  → {pages_cache} page(s) servie(s) par le cache (0 token, 0 $).")

        return results, extractor

    # ── Vérification de conversion ────────────────────────────────────

    def verifier_conversion(self, reference=None, converti=None):
        """Compare la lecture indépendante du scan à la conversion, cellule par cellule.

        reference : chemin (.pdf, .jsonl, .docx, dossier d'images) ou liste de
                    résultats ; None = document source (Doc. 1), relu par Tesseract.
        converti  : idem ; None = résultats de la dernière conversion en mémoire.
        """
        from data_dictionary import get_dictionary
        from verificateur import verifier

        if reference is None:
            reference = self.word_file
        if converti is None:
            if self._derniers_resultats is None:
                raise RuntimeError(
                    "Aucune conversion en mémoire : indiquez le document converti."
                )
            converti = self._derniers_resultats

        self._log("Vérification de la conversion — lecture indépendante du scan "
                  f"(Tesseract psm {Config.VERIF_RELECTURE_PSM}, "
                  f"{Config.VERIF_RELECTURE_DPI} DPI)…")
        ref = self._charger_pivots(reference, relecture=True)
        self._log("  Lecture du document converti…")
        conv = self._charger_pivots(converti)

        self._progress(0.95, "Comparaison des deux lectures…")
        dictionnaire = get_dictionary()
        rapport = verifier(
            ref, conv, colonnes=list(self.template.columns),
            valeurs_connues={c: dictionnaire.get_all(c) for c in self.template.columns},
            distance=BornierTableExtractor._levenshtein,
        )
        self._log(
            f"  → {len(rapport.a_verifier)} divergence(s) à vérifier — "
            f"concordance {rapport.concordance * 100:.1f} % "
            f"({len(rapport.pages_appariees)} page(s) appariée(s))"
        )
        if rapport.pages_ref_orphelines or rapport.pages_conv_orphelines:
            self._log(
                f"  ⚠ Pages sans partenaire — scan : {rapport.pages_ref_orphelines or 'aucune'}"
                f", converti : {rapport.pages_conv_orphelines or 'aucune'}"
            )
        self._progress(1.0, "Vérification terminée.")
        return rapport

    def _charger_pivots(self, source, relecture: bool = False) -> List[Dict]:
        """Transforme une source (résultats, .pdf, .jsonl, .docx, dossier) en résultats pivot.

        relecture=True : un scan (.pdf, .docx, dossier d'images) est relu par
        relecture_scan, indépendamment du moteur de conversion (ocr_processor).
        """
        if isinstance(source, dict):
            return [source]
        if isinstance(source, (list, tuple)):
            return list(source)
        chemin = Path(source)
        if not chemin.exists():
            raise FileNotFoundError(f"Introuvable : {chemin}")
        suffixe = chemin.suffix.lower()
        if relecture and suffixe != '.jsonl':
            return self._relire_scan(chemin)
        with _mode_ocr_tesseract():
            if suffixe == '.pdf':
                from pdf_extractor import PdfTableExtractor
                resultats, _ = PdfTableExtractor(template=self.template).extract_all(
                    chemin, cancel_check=self._est_annule
                )
                return resultats
            if suffixe == '.jsonl':
                from claude_ocr import LogReplayer
                return LogReplayer(chemin, self.template).replay_all()
            if chemin.is_dir():
                return self._lire_images_tesseract(self._images_du_dossier(chemin))
            if suffixe == '.docx':
                with tempfile.TemporaryDirectory() as tmp:
                    for i, (donnees, ext) in enumerate(
                            ImageExtractor(str(chemin)).extract_images(), 1):
                        (Path(tmp) / f"bornier_{i}.{ext}").write_bytes(donnees)
                    return self._lire_images_tesseract(self._images_du_dossier(Path(tmp)))
        raise ValueError(
            f"Format non supporté pour la vérification : {chemin.name}\n"
            "Formats acceptés : .pdf, .jsonl, .docx, dossier d'images."
        )

    @staticmethod
    def _images_du_dossier(dossier: Path) -> List[Path]:
        def _num(p: Path) -> int:
            nums = re.findall(r'\d+', p.stem)
            return int(nums[0]) if nums else 0

        return sorted(
            (f for f in dossier.iterdir()
             if f.is_file() and f.suffix.lower() in ('.jpg', '.jpeg', '.png', '.bmp')),
            key=_num,
        )

    def _relire_scan(self, chemin: Path) -> List[Dict]:
        """Relecture indépendante d'un scan (.pdf, .docx, dossier d'images)."""
        import relecture_scan
        colonnes = list(self.template.columns)
        if chemin.suffix.lower() == '.pdf':
            return relecture_scan.relire_pdf(chemin, colonnes, annule=self._est_annule)
        if chemin.is_dir():
            return self._relire_images(self._images_du_dossier(chemin), colonnes)
        if chemin.suffix.lower() == '.docx':
            with tempfile.TemporaryDirectory() as tmp:
                for i, (donnees, ext) in enumerate(
                        ImageExtractor(str(chemin)).extract_images(), 1):
                    (Path(tmp) / f"bornier_{i}.{ext}").write_bytes(donnees)
                return self._relire_images(self._images_du_dossier(Path(tmp)), colonnes)
        raise ValueError(
            f"Format non supporté pour la vérification : {chemin.name}\n"
            "Formats acceptés : .pdf, .jsonl, .docx, dossier d'images."
        )

    def _relire_images(self, images: List[Path], colonnes: List[str]) -> List[Dict]:
        """Relecture indépendante image par image (arrêt coopératif respecté)."""
        import relecture_scan
        from PIL import Image
        resultats: List[Dict] = []
        for i, image in enumerate(images):
            if self._est_annule():
                self._log(f"  ⏹ Lecture arrêtée — {i}/{len(images)} images lues.")
                break
            self._progress(0.9 * i / max(len(images), 1),
                           f"Relecture du scan {i + 1}/{len(images)}…")
            with Image.open(image) as img:
                resultat = relecture_scan.relire_image(img.convert('RGB'), colonnes)
            resultat.update(image_path=str(image))
            resultats.append(resultat)
        return resultats

    def _lire_images_tesseract(self, images: List[Path]) -> List[Dict]:
        """OCR Tesseract image par image, sans callbacks interactifs."""
        extracteur = BornierTableExtractor(
            tesseract_path=Config.TESSERACT_PATH,
            language=Config.OCR_LANGUAGE,
            template=self.template,
        )
        resultats: List[Dict] = []
        for i, image in enumerate(images):
            if self._est_annule():
                self._log(f"  ⏹ Lecture arrêtée — {i}/{len(images)} images lues.")
                break
            self._progress(
                0.9 * i / max(len(images), 1), f"Lecture Tesseract {i + 1}/{len(images)}…"
            )
            resultats.append(extracteur.extract(image))
        return resultats


def main(argv: Optional[List[str]] = None) -> int:
    """Ligne de commande : python converter.py verifier <scan> <converti>."""
    import argparse
    import sys

    from verificateur import formater_rapport

    parser = argparse.ArgumentParser(prog='converter.py')
    sous = parser.add_subparsers(dest='commande', required=True)
    v = sous.add_parser('verifier', help="Compare un scan à sa conversion")
    v.add_argument('scan', help="Document scanné d'origine (.pdf, .docx, .jsonl, dossier)")
    v.add_argument('converti', help="Document converti (.pdf ou .jsonl)")
    v.add_argument('--modele', default=None, help="Nom du modèle de tableau")
    v.add_argument('--rapport', default=None, help="Fichier texte où écrire le rapport")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    template = None
    if args.modele:
        from template import TemplateManager
        template = TemplateManager().get(args.modele)
    conv = Converter(
        word_file=Path(args.scan), output_dir=Path('.'), template=template,
        on_log=lambda message: print(message),
    )
    rapport = conv.verifier_conversion(reference=args.scan, converti=args.converti)
    texte = formater_rapport(rapport)
    print(texte)
    if args.rapport:
        Path(args.rapport).write_text(texte, encoding='utf-8')
    return 1 if rapport.a_verifier else 0


if __name__ == '__main__':
    raise SystemExit(main())
