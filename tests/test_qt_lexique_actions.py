"""Phase 2E étape 5 — actions Lexique de l'écran Réglages (pur, hors Qt) : ajouter un Excel corrigé
(code existant ajouter_au_lexique) et lire les formes retenues depuis la Relecture (feuille
« Retenues » de lexique_utilisateur.xlsx). Classeurs fabriqués, dossier isolé."""
import openpyxl

from config import Config
from trios_qt import lexique_actions


def _excel_corrige(chemin, feuille, formes):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = feuille
    for f in formes:
        ws.append([f])
    wb.save(chemin)
    return chemin


class TestAjouter:

    def test_ajoute_un_excel_corrige(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "QUALITE_LEXIQUE_DOSSIER", tmp_path / "lex", raising=False)
        src = _excel_corrige(tmp_path / "corrige.xlsx", Config.QUALITE_LEXIQUE_FEUILLE,
                             ["TC IDPO1", "OC FS 14"])
        ok, message = lexique_actions.ajouter(src)
        assert ok is True
        assert "forme" in message                   # bilan des formes apportées
        assert (tmp_path / "lex" / "corrige.xlsx").exists()

    def test_refuse_un_fichier_non_xlsx(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "QUALITE_LEXIQUE_DOSSIER", tmp_path / "lex", raising=False)
        mauvais = tmp_path / "note.txt"
        mauvais.write_text("x", encoding="utf-8")
        ok, message = lexique_actions.ajouter(mauvais)
        assert ok is False
        assert message                              # message clair, pas d'exception


class TestFormesRetenues:

    def test_lit_les_formes_de_la_feuille_retenues(self, tmp_path, monkeypatch):
        import lexique_reference
        monkeypatch.setattr(Config, "QUALITE_LEXIQUE_DOSSIER", tmp_path / "lex", raising=False)
        lexique_reference.retenir_forme("SIGNAL", "TC IDPO8", "TC IDPO1")
        formes = lexique_actions.formes_retenues()
        assert any(f["valeur_retenue"] == "TC IDPO1" and f["colonne"] == "SIGNAL"
                   for f in formes)

    def test_aucun_fichier_rend_liste_vide(self, tmp_path, monkeypatch):
        monkeypatch.setattr(Config, "QUALITE_LEXIQUE_DOSSIER", tmp_path / "vide", raising=False)
        assert lexique_actions.formes_retenues() == []
