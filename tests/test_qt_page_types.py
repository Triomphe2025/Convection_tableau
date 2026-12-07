"""Phase 2E étape 4a — écran Types (par l'écran) : liste par famille, détail, Tester sur un
fichier (detecter_type), Dupliquer (modèle utilisateur), navigation. MODELES_UTILISATEUR isolé
par test. Données fabriquées / fixtures du dépôt.
"""
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from config import Config  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_types import PageTypes  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
_JOURNAL = str(FIXTURES / "journal_claude_6A23111PE102.jsonl")


@pytest.fixture
def page(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "MODELES_UTILISATEUR", tmp_path / "templates.json", raising=False)
    creer_application([])

    def _fabrique():
        p = PageTypes()
        qtbot.addWidget(p)
        return p
    return _fabrique


class TestListeParFamille:

    def test_contient_les_familles_integrees_et_les_modeles(self, page):
        p = page()
        assert "Bornier standard" in p.items_types
        for integre in ("Plan", "Excel", "Journal"):
            assert integre in p.items_types


class TestDetail:

    def test_selection_met_a_jour_le_detail(self, page):
        p = page()
        p.selectionner_type("Bornier standard")
        assert p.detail_titre.text() == "Bornier standard"
        assert "BORNE" in p.tags_colonnes          # colonnes en étiquettes
        assert "PET" in p.tags_pied                 # champs du pied en étiquettes
        assert "Relecture" in p.detail_lecture.text()

    def test_type_integre_desactive_modifier_et_dupliquer(self, page):
        p = page()
        p.selectionner_type("Plan")
        assert p.bouton_modifier.isEnabled() is False
        assert p.bouton_dupliquer.isEnabled() is False


class TestTester:

    def test_detecte_un_journal(self, page):
        p = page()
        type_, _conf, _preuves = p.tester_fichier(choisir_fn=lambda: _JOURNAL)
        assert type_.nom == "Journal"
        assert "Journal" in p.etiquette_test.text()

    def test_annulation_ne_change_rien(self, page):
        p = page()
        assert p.tester_fichier(choisir_fn=lambda: "") is None
        assert p.etiquette_test.text() == ""


class TestDupliquer:

    def test_cree_une_copie_modele_utilisateur(self, page):
        from template import TemplateManager
        p = page()
        p.selectionner_type("Bornier standard")
        nom = p.dupliquer()
        assert nom == "Bornier standard (copie)"
        assert nom in p.items_types                                   # dans la liste
        assert nom in {m.name for m in TemplateManager().all()}       # persisté (utilisateur)

    def test_integre_non_duplicable(self, page):
        p = page()
        p.selectionner_type("Plan")
        assert p.dupliquer() is None


class TestNavigation:

    def test_breadcrumb_reglages_emet(self, page):
        p = page()
        recus = []
        p.retour_reglages.connect(lambda: recus.append(True))
        p.lien_reglages.click()
        assert recus == [True]

    def test_modifier_ouvre_l_editeur_sur_une_copie_pour_un_livre(self, page):
        p = page()
        p.selectionner_type("Bornier standard")     # modèle livré
        editeur = p.preparer_editeur_modifier()
        assert editeur.champ_nom.text() == "Bornier standard (copie)"

    def test_nouveau_ouvre_l_editeur(self, page):
        p = page()
        editeur = p.preparer_editeur_nouveau()
        assert "Nouveau type" in editeur.champ_nom.text()

    def test_apres_edition_le_type_apparait_dans_la_liste(self, page):
        p = page()
        p.selectionner_type("Bornier standard")

        def _ouvrir(editeur):
            editeur.champ_nom.setText("Issu de l'éditeur")
            editeur.enregistrer()

        p.modifier_courant(ouvrir_fn=_ouvrir)
        assert "Issu de l'éditeur" in p.items_types

    def test_commencer_assistant_emet(self, page):
        p = page()
        recus = []
        p.commencer_assistant.connect(lambda: recus.append(True))
        p.lien_commencer.click()
        assert recus == [True]
