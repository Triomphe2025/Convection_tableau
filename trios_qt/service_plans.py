"""Service de conversion Plans → DXF (phase 2F) : pilote cad.convert_to_dxf dans un fil pour une
série de plans et en relaie des événements (étape affichée, compteurs, entités, fin par plan).

Pause / Arrêter se font ENTRE deux plans (threading.Event), jamais au milieu d'une vectorisation
(le pipeline n'est pas interruptible en cours). Le pipeline s'injecte (`convertir_fn`) : les tests
passent un faux pipeline qui émet des événements, sans aucun calcul réel. Ne lève jamais vers l'UI.
"""
import threading
from pathlib import Path

from trios_qt import plans


class ServicePlans:
    """Convertit une série de plans en DXF dans un fil ; émet des événements (dict) par étape."""

    def __init__(self, travaux, params, convertir_fn=None, on_evenement=None, repere_fn=None,
                 assembler_fn=None, compter_folios_fn=None):
        self._travaux = list(travaux)          # [(source: Path, dossier_sortie: Path), …]
        self._params = dict(params or {})
        self._convertir = convertir_fn or _convertir_reel
        self._on_evenement = on_evenement or (lambda e: None)
        self._repere = repere_fn or _repere_reel
        self._assembler = assembler_fn or _assembler_reel
        self._compter_folios = compter_folios_fn or _compter_folios_reel
        self._champs = None                    # carte « Dossier » (défini par definir_dossier)
        self._gabarit = None
        self._sortie = None
        self._pause = threading.Event()
        self._pause.set()                      # SET = en marche ; CLEAR = en pause
        self._arret = threading.Event()
        self._thread = None

    def definir_dossier(self, champs, gabarit, sortie) -> None:
        """Après la vectorisation, assemble un dossier (PGDG + folios) avec ces valeurs de carte,
        ce gabarit et ce chemin de sortie. Sans gabarit : vectorisation seule."""
        self._champs = champs
        self._gabarit = gabarit
        self._sortie = sortie

    # ── Pilotage ──────────────────────────────────────────────────────
    def demarrer(self) -> None:
        self._thread = threading.Thread(target=self.executer, name="plans", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._pause.clear()

    def reprendre(self) -> None:
        self._pause.set()

    def arreter(self) -> None:
        self._arret.set()
        self._pause.set()                      # débloque une pause pour que l'arrêt soit vu

    def en_pause(self) -> bool:
        return not self._pause.is_set()

    def attendre(self, timeout=None) -> bool:
        if self._thread is None:
            return True
        self._thread.join(timeout)
        return not self._thread.is_alive()

    # ── Exécution (appelable directement par les tests, sans fil) ──────
    def executer(self) -> None:
        total = len(self._travaux)
        dxfs = []
        for i, (source, dossier) in enumerate(self._travaux):
            if self._arret.is_set():
                self._emettre({"type": "arrete"})
                return
            self._pause.wait()                 # pause coopérative entre deux plans
            if self._arret.is_set():
                self._emettre({"type": "arrete"})
                return
            dxf = self._convertir_un(i, total, Path(source), Path(dossier))
            if dxf:
                dxfs.append(dxf)
        self._assembler_dossier(dxfs)
        self._emettre({"type": "fini"})

    def _assembler_dossier(self, dxfs) -> None:
        # Assemble le dossier (PGDG + folios) des plans vectorisés ; ne lève jamais vers l'UI.
        if not (self._champs and self._gabarit and self._sortie and dxfs):
            return
        try:
            chemin = self._assembler(dxfs, self._gabarit, self._champs, self._sortie)
        except Exception as exc:
            self._emettre({"type": "erreur", "nom": "dossier", "message": str(exc)})
            return
        self._emettre({"type": "dossier_fini", "dxf": str(chemin),
                       "folios": self._compter_sans_echec(chemin)})

    def _compter_sans_echec(self, chemin):
        # Nombre de folios du dossier produit (écran de fin) ; ne fait jamais échouer la série.
        try:
            return int(self._compter_folios(chemin))
        except Exception:
            return None

    def _convertir_un(self, index, total, source, dossier) -> None:
        debut = {"type": "plan_debut", "index": index, "total": total, "nom": source.name}
        debut.update(self._repere_sans_echec(source))
        self._emettre(debut)
        compteurs = {}

        def on_step_start(nom):
            self._emettre({"type": "etape", "nom": plans.etape_affichee(nom)})

        def on_step_done(nom, info):
            compteurs.update(info or {})
            self._emettre({"type": "etape_finie", "nom": plans.etape_affichee(nom),
                           "compteurs": dict(compteurs)})

        def on_entities(paquet):
            self._emettre({"type": "entites", "paquet": paquet})

        def on_apercu(etape_interne, image):
            chemin = self._ecrire_apercu(source, etape_interne, image)
            if chemin is not None:
                self._emettre({"type": "apercu", "etape": plans.etape_affichee(etape_interne),
                               "etape_interne": etape_interne, "image": chemin})

        try:
            dxf = self._convertir(source, dossier, params=self._params,
                                  on_step_start=on_step_start, on_step_done=on_step_done,
                                  on_entities=on_entities, on_apercu=on_apercu,
                                  on_log=lambda *a, **k: None)
        except Exception as exc:               # jamais propagé à l'UI
            self._emettre({"type": "erreur", "index": index, "nom": source.name,
                           "message": str(exc)})
            return None
        self._emettre({"type": "plan_fini", "index": index, "nom": source.name,
                       "dxf": str(dxf), "compteurs": dict(compteurs)})
        return str(dxf)

    # Couleur BGR de la couche d'aperçu par étape interne (teinte posée sur le scan).
    _COULEURS_APERCU = {
        "pretraitement": (200, 180, 180),      # nettoyage : gris-bleu clair
        "separation": (60, 160, 230),          # zones de texte : orange
        "squelettisation": (230, 200, 90),     # squelette : cyan
    }

    def _ecrire_apercu(self, source, etape_interne, image):
        # Écrit la couche d'aperçu (pixels de l'étape teintés, fond transparent) en PNG ; rend son
        # chemin, ou None (couleur inconnue / échec). Ne lève jamais.
        couleur = self._COULEURS_APERCU.get(etape_interne)
        if couleur is None or image is None:
            return None
        try:
            import tempfile

            import cv2
            import numpy as np
            masque = np.asarray(image)
            if masque.ndim != 2:
                return None
            h, w = masque.shape
            bgra = np.zeros((h, w, 4), dtype=np.uint8)
            actif = masque > 0
            for i in range(3):
                bgra[:, :, i][actif] = couleur[i]
            bgra[:, :, 3][actif] = 200          # alpha : couche translucide sur le scan
            dossier = Path(tempfile.gettempdir()) / "triosse_apercu"
            dossier.mkdir(parents=True, exist_ok=True)
            chemin = dossier / f"{Path(source).stem}_{etape_interne}.png"
            if cv2.imwrite(str(chemin), bgra):
                return str(chemin)
        except Exception:
            return None
        return None

    def _repere_sans_echec(self, source) -> dict:
        # Repère du scan pour plan_debut (image à afficher, scale, dims pixel, DPI, sens de y) ;
        # ne fait jamais échouer un plan. Traduit les clés de repere_scan vers l'événement.
        try:
            r = dict(self._repere(source) or {})
        except Exception:
            return {"scan": str(source)}
        return {
            "scan": r.get("image_path") or str(source),
            "scan_w_px": r.get("w_px", 0),
            "scan_h_px": r.get("h_px", 0),
            "scale": r.get("scale", 1.0),
            "dpi": r.get("dpi"),
            "y_vers_haut": r.get("y_vers_haut", False),
        }

    def _emettre(self, evenement) -> None:
        self._on_evenement(evenement)


def _convertir_reel(source, dossier, params, on_step_start, on_step_done, on_entities, on_log,
                    on_apercu=None):
    from cad import convert_to_dxf
    return convert_to_dxf(source, dossier, params=params, on_log=on_log,
                          on_step_start=on_step_start, on_step_done=on_step_done,
                          on_entities=on_entities, on_apercu=on_apercu)


def _repere_reel(source):
    from cad import repere_scan
    return repere_scan(source)


def _assembler_reel(dxfs, gabarit, champs, sortie):
    from cad import dossier_plans
    return dossier_plans.assembler_dossier(dxfs, gabarit, champs, sortie, pages_garde=True)


def _compter_folios_reel(chemin):
    from cad import dossier_plans
    return dossier_plans.compter_folios(chemin)
