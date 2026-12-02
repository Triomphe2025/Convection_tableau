"""Retouches 2D (A7) — résumé réel : chiffres de fin de conversion dans l'enveloppe et à l'écran.

construire_resume (pur) dérive tableaux / pages / natures / coût / durée / cache des résultats ;
le Converter l'écrit dans l'enveloppe ; l'écran Terminé l'affiche (aucune carte à 0).
"""
import json
import tempfile
from glob import glob
from pathlib import Path

import pytest

import resume_termine as rt

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class TestConstruireResume:

    def _resultats(self):
        return [
            {"success": True, "detection_method": "claude-vision", "lecture_cache": False,
             "api_usage": {"model": "claude-sonnet-5-5", "input_tokens": 1000,
                           "output_tokens": 200}},
            {"success": True, "detection_method": "pdf-grille"},
            {"success": True, "detection_method": "claude-vision", "lecture_cache": True,
             "api_usage": {"model": "claude-sonnet-5-5", "input_tokens": 0, "output_tokens": 0}},
        ]

    def test_chiffres_de_base(self):
        r = rt.construire_resume("doc.pdf", self._resultats(), tableaux=2, secondes=90)
        assert r["fichier"] == "doc.pdf"
        assert r["tableaux"] == 2
        assert r["pages_total"] == 3
        assert r["duree_s"] == 90

    def test_natures_coht_et_cache(self):
        r = rt.construire_resume("doc.pdf", self._resultats(), tableaux=2, secondes=90)
        assert r["natures"] == {"scan": 2, "vectoriel": 1}
        # 1000 entrée × 2$/M + 200 sortie × 10$/M = 0,004 $
        assert round(r["cout_usd"], 4) == 0.004
        assert r["pages_servies_cache"] == 1


class TestConverterEcritResume:

    def test_rejeu_ecrit_un_resume_dans_l_enveloppe(self):
        from config import Config  # noqa: F401
        from converter import Converter
        from template import TemplateManager
        journal = FIXTURES / "rejeu_claude" / "223111PE011_extrait_10pages_claude.jsonl"
        if not journal.exists():
            pytest.skip("journal de fixture absent")
        tpl = TemplateManager().get("REPARTITEUR 2")
        with tempfile.TemporaryDirectory() as sortie:
            Converter(word_file=journal, output_dir=Path(sortie), template=tpl,
                      on_log=lambda *a, **k: None).run()
            pj = glob(str(Path(sortie) / "*_points.json"))[0]
            env = json.loads(Path(pj).read_text(encoding="utf-8"))
        assert env.get("resume") is not None
        assert env["resume"]["tableaux"] > 0
        assert env["resume"]["pages_total"] > 0


class TestFenetreAfficheResume:

    def test_voir_resume_remplit_les_cartes(self, qtbot, tmp_path):
        pytest.importorskip("PySide6")
        import evenements as ev
        from trios_qt.application import creer_application
        from trios_qt.fenetre import FenetrePrincipale
        resume = {"fichier": "DOC.pdf", "tableaux": 5, "pages_total": 10,
                  "natures": {"scan": 9, "vectoriel": 1}, "duree_s": 120, "cout_usd": 0.9,
                  "pages_servies_cache": 3}
        env = {"version": 1, "document": "DOC", "excel": str(tmp_path / "x.xlsx"),
               "resume": resume,
               "points": [{"id": "c0", "etat": "a_voir", "sorte": "qualite",
                           "cellule_excel": "C1", "page": 24, "bornier": "B"}]}
        pj = tmp_path / "doc_points.json"
        pj.write_text(json.dumps(env, ensure_ascii=False), encoding="utf-8")
        creer_application([])
        f = FenetrePrincipale(fabrique_service=lambda *a, **k: None)
        qtbot.addWidget(f)
        f._sur_evenement_fenetre(ev.Evenement(type=ev.FIN, points=str(pj)))
        f._voir_resume()
        assert f.ecran_courant() == "termine"
        assert f.page_termine.val_tableaux.text() == "5"
        assert f.page_termine.val_pages.text() == "10"
        assert f.page_termine.val_cout.text() not in ("0,00 $", "0")
