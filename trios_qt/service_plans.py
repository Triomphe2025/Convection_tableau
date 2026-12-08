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

    def __init__(self, travaux, params, convertir_fn=None, on_evenement=None):
        self._travaux = list(travaux)          # [(source: Path, dossier_sortie: Path), …]
        self._params = dict(params or {})
        self._convertir = convertir_fn or _convertir_reel
        self._on_evenement = on_evenement or (lambda e: None)
        self._pause = threading.Event()
        self._pause.set()                      # SET = en marche ; CLEAR = en pause
        self._arret = threading.Event()
        self._thread = None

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
        for i, (source, dossier) in enumerate(self._travaux):
            if self._arret.is_set():
                self._emettre({"type": "arrete"})
                return
            self._pause.wait()                 # pause coopérative entre deux plans
            if self._arret.is_set():
                self._emettre({"type": "arrete"})
                return
            self._convertir_un(i, total, Path(source), Path(dossier))
        self._emettre({"type": "fini"})

    def _convertir_un(self, index, total, source, dossier) -> None:
        self._emettre({"type": "plan_debut", "index": index, "total": total,
                       "nom": source.name})
        compteurs = {}

        def on_step_start(nom):
            self._emettre({"type": "etape", "nom": plans.etape_affichee(nom)})

        def on_step_done(nom, info):
            compteurs.update(info or {})
            self._emettre({"type": "etape_finie", "nom": plans.etape_affichee(nom),
                           "compteurs": dict(compteurs)})

        def on_entities(paquet):
            self._emettre({"type": "entites", "paquet": paquet})

        try:
            dxf = self._convertir(source, dossier, params=self._params,
                                  on_step_start=on_step_start, on_step_done=on_step_done,
                                  on_entities=on_entities, on_log=lambda *a, **k: None)
        except Exception as exc:               # jamais propagé à l'UI
            self._emettre({"type": "erreur", "index": index, "nom": source.name,
                           "message": str(exc)})
            return
        self._emettre({"type": "plan_fini", "index": index, "nom": source.name,
                       "dxf": str(dxf), "compteurs": dict(compteurs)})

    def _emettre(self, evenement) -> None:
        self._on_evenement(evenement)


def _convertir_reel(source, dossier, params, on_step_start, on_step_done, on_entities, on_log):
    # on_entities (tracé progressif) sera transmis à convert_to_dxf en F4 (callback vectoriseur).
    from cad import convert_to_dxf
    return convert_to_dxf(source, dossier, params=params, on_log=on_log,
                          on_step_start=on_step_start, on_step_done=on_step_done)
