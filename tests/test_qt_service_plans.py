"""Phase 2F F3b — ServicePlans piloté par un FAUX pipeline (aucun calcul CAD réel).

Les étapes internes du vectoriseur sont relayées en étapes affichées, les compteurs s'accumulent,
la fin de chaque plan et la fin de série sont émises ; Arrêter entre deux plans stoppe la série.
Données fabriquées.
"""
from trios_qt.service_plans import ServicePlans


def _faux_pipeline(source, dossier, params, on_step_start, on_step_done, on_entities, on_log,
                   on_apercu=None):
    on_step_start("separation")
    on_step_done("separation", {"text_px": 10, "geom_px": 20})
    on_step_start("vectorisation")
    on_entities([("GEOMETRIE", [(0, 0), (1, 1)])])
    on_step_done("vectorisation", {"geom": 5, "texte": 3})
    on_step_start("export")
    on_step_done("export", {"total": 8})
    return dossier / (source.stem + ".dxf")


class TestEvenements:

    def _lancer(self, travaux):
        events = []
        svc = ServicePlans(travaux, {"max_samples": 180},
                           convertir_fn=_faux_pipeline, on_evenement=events.append)
        svc.executer()
        return events

    def test_etapes_affichees_relayees(self, tmp_path):
        events = self._lancer([(tmp_path / "a.pdf", tmp_path)])
        etapes = [e["nom"] for e in events if e["type"] == "etape"]
        assert etapes == ["Textes et traits", "Vecteurs", "Export DXF"]   # 7 internes → affichées

    def test_compteurs_s_accumulent(self, tmp_path):
        events = self._lancer([(tmp_path / "a.pdf", tmp_path)])
        finies = [e for e in events if e["type"] == "etape_finie"]
        assert finies[-1]["compteurs"]["geom"] == 5
        assert finies[-1]["compteurs"]["text_px"] == 10   # cumulé depuis l'étape précédente

    def test_entites_relayees(self, tmp_path):
        events = self._lancer([(tmp_path / "a.pdf", tmp_path)])
        paquets = [e for e in events if e["type"] == "entites"]
        assert paquets and paquets[0]["paquet"][0][0] == "GEOMETRIE"

    def test_fin_par_plan_et_fin_de_serie(self, tmp_path):
        events = self._lancer([(tmp_path / "a.pdf", tmp_path), (tmp_path / "b.pdf", tmp_path)])
        finis = [e for e in events if e["type"] == "plan_fini"]
        assert [e["nom"] for e in finis] == ["a.pdf", "b.pdf"]
        assert events[-1]["type"] == "fini"

    def test_pipeline_qui_leve_devient_une_erreur(self, tmp_path):
        def _leve(*a, **k):
            raise RuntimeError("boom")
        events = []
        svc = ServicePlans([(tmp_path / "a.pdf", tmp_path)], {}, convertir_fn=_leve,
                           on_evenement=events.append)
        svc.executer()                                   # ne lève pas
        assert any(e["type"] == "erreur" for e in events)
        assert events[-1]["type"] == "fini"


class TestDossierFolios:
    """dossier_fini porte le nombre de folios (compté sur le DXF assemblé, injecté ici)."""

    def test_dossier_fini_porte_le_nombre_de_folios(self, tmp_path):
        events = []
        svc = ServicePlans(
            [(tmp_path / "a.pdf", tmp_path)], {}, convertir_fn=_faux_pipeline,
            on_evenement=events.append,
            assembler_fn=lambda dxfs, gab, champs, sortie: str(tmp_path / "d.dxf"),
            compter_folios_fn=lambda chemin: 3)
        svc.definir_dossier({"titre": "T"}, "gab.dxf", str(tmp_path / "d.dxf"))
        svc.executer()
        df = [e for e in events if e["type"] == "dossier_fini"]
        assert df and df[0]["folios"] == 3

    def test_compter_folios_qui_leve_laisse_None(self, tmp_path):
        def _leve(chemin):
            raise RuntimeError("illisible")
        events = []
        svc = ServicePlans(
            [(tmp_path / "a.pdf", tmp_path)], {}, convertir_fn=_faux_pipeline,
            on_evenement=events.append,
            assembler_fn=lambda dxfs, gab, champs, sortie: str(tmp_path / "d.dxf"),
            compter_folios_fn=_leve)
        svc.definir_dossier({"titre": "T"}, "gab.dxf", str(tmp_path / "d.dxf"))
        svc.executer()                                   # ne lève pas
        df = [e for e in events if e["type"] == "dossier_fini"]
        assert df and df[0]["folios"] is None


class TestArret:

    def test_arreter_avant_le_premier_plan(self, tmp_path):
        events = []
        svc = ServicePlans([(tmp_path / "a.pdf", tmp_path)], {}, convertir_fn=_faux_pipeline,
                           on_evenement=events.append)
        svc.arreter()
        svc.executer()
        assert [e["type"] for e in events] == ["arrete"]   # aucun plan traité

    def test_arreter_entre_deux_plans(self, tmp_path):
        events = []

        def _pipeline_qui_arrete(source, dossier, params, on_step_start, on_step_done,
                                 on_entities, on_log, on_apercu=None):
            if source.name == "a.pdf":
                svc.arreter()                              # demande l'arrêt après le 1er plan
            return dossier / (source.stem + ".dxf")

        svc = ServicePlans([(tmp_path / "a.pdf", tmp_path), (tmp_path / "b.pdf", tmp_path)], {},
                           convertir_fn=_pipeline_qui_arrete, on_evenement=events.append)
        svc.executer()
        noms = [e["nom"] for e in events if e["type"] == "plan_fini"]
        assert noms == ["a.pdf"]                           # b.pdf n'est pas traité
        assert events[-1]["type"] == "arrete"
