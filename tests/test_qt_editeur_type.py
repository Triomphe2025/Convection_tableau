"""Phase 2E étape 4b — éditeur de type (Modifier) : aller-retour de CHAQUE champ modifiable
(ajout 2), noms refusés (ajout 3), échec d'écriture détecté + modifications gardées (ajout 4).

MODELES_UTILISATEUR isolé par test ; un modèle livré édité devient un modèle utilisateur (le livré
reste intact). Le filet « mêmes cellules » reste vert (vérifié par la suite). Données fabriquées.
"""
import pytest

pytest.importorskip("PySide6")

from config import Config  # noqa: E402
from template import TableTemplate, TemplateManager  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.editeur_type import EditeurType  # noqa: E402


@pytest.fixture
def editeur(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "MODELES_UTILISATEUR", tmp_path / "templates.json", raising=False)
    creer_application([])

    def _fabrique(nom_base="Bornier standard"):
        gestionnaire = TemplateManager()
        base = gestionnaire.get(nom_base)
        # Comme à l'ouverture sur un modèle livré : on édite une copie sous un nom libre.
        import copy
        modele = copy.deepcopy(base)
        modele.name = f"{nom_base} (copie)"
        e = EditeurType(modele, gestionnaire)
        qtbot.addWidget(e)
        return e, gestionnaire
    return _fabrique


def _recharger(nom):
    return TemplateManager().get(nom)


class TestAllerRetourChamps:
    """Ajout 2 : chaque champ modifié à l'écran est relu par un nouveau TemplateManager."""

    def test_nom(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("Mon type à moi")
        ok, _msg = e.enregistrer()
        assert ok
        assert _recharger("Mon type à moi").name == "Mon type à moi"

    def test_colonnes_et_largeurs(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("Type colonnes")
        e.champ_colonnes.setPlainText("FIL = 8\nTENANT = 22\nSIGNAL = 40")
        ok, _msg = e.enregistrer()
        assert ok
        relu = _recharger("Type colonnes")
        assert relu.columns == ["FIL", "TENANT", "SIGNAL"]
        assert relu.col_width("SIGNAL") == 40

    def test_champs_du_pied(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("Type pied")
        e.champ_pied.setPlainText("CABLE = CABLE\nTYPE = TYPE")
        ok, _msg = e.enregistrer()
        assert ok
        relu = _recharger("Type pied")
        assert [c["key"] for c in relu.footer_extract_fields] == ["CABLE", "TYPE"]

    def test_mots_de_reconnaissance_et_cartouche(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("Type reconnaissance")
        e.champ_reconnaissance.setPlainText("NO PLAN\nP.E.T\nCABLE :")
        e.champ_cartouche.setText("SIEMENS")
        ok, _msg = e.enregistrer()
        assert ok
        relu = _recharger("Type reconnaissance")
        assert relu.footer_detect_keywords == ["NO PLAN", "P.E.T", "CABLE :"]
        assert relu.footer_left_label == "SIEMENS"


class TestNomsRefuses:
    """Ajout 3 : nom livré ou déjà pris refusé, avec message clair."""

    def test_nom_livre_refuse(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("Bornier standard")   # nom d'un modèle livré
        ok, message = e.enregistrer()
        assert ok is False
        assert "livré" in message.lower()
        assert _recharger("Bornier standard").columns == TemplateManager().get(
            "Bornier standard").columns   # le modèle livré n'a pas bougé

    def test_nom_deja_pris_refuse(self, editeur):
        e, gestionnaire = editeur()
        gestionnaire.add_or_update(TableTemplate(name="Déjà là", columns=["A"]))
        e2, _ = editeur()
        e2.champ_nom.setText("Déjà là")
        ok, message = e2.enregistrer()
        assert ok is False
        assert "existe" in message.lower() or "pris" in message.lower()

    def test_nom_vide_refuse(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("   ")
        ok, message = e.enregistrer()
        assert ok is False
        assert message


class TestEchecEcriture:
    """Ajout 4 : si la sauvegarde n'a rien écrit, message clair et modifications gardées."""

    def test_echec_detecte_et_modifications_gardees(self, editeur):
        e, _ = editeur()
        e.champ_nom.setText("Type perdu")
        e.champ_colonnes.setPlainText("X = 10")
        # add_or_update qui avale l'erreur (n'écrit rien), comme TemplateManager.save.
        e._gestionnaire.add_or_update = lambda _t: None
        ok, message = e.enregistrer()
        assert ok is False
        assert message
        assert e.champ_colonnes.toPlainText() == "X = 10"   # modifications toujours là
        assert _recharger("Type perdu").name != "Type perdu"  # rien enregistré


class TestSauvegardeBak:
    """Avant la première écriture, une copie .bak du fichier modifié est gardée."""

    def test_bak_cree_avant_ecriture(self, editeur, tmp_path):
        fichier = tmp_path / "templates.json"
        fichier.write_text('{"Ancien": {"name": "Ancien", "columns": ["A"]}}', encoding="utf-8")
        e, _ = editeur()
        e.champ_nom.setText("Nouveau type")
        ok, _msg = e.enregistrer()
        assert ok
        assert (tmp_path / "templates.json.bak").exists()


def _editeur_sur(qtbot, modele, gestionnaire, nom_origine):
    import copy
    e = EditeurType(copy.deepcopy(modele), gestionnaire, nom_origine=nom_origine)
    qtbot.addWidget(e)
    return e


@pytest.fixture
def contexte(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(Config, "MODELES_UTILISATEUR", tmp_path / "templates.json", raising=False)
    creer_application([])
    return TemplateManager


class TestRenommer:
    """Retouche 2E A1 : renommer un type utilisateur supprime l'ancien nom (plus de doublon)."""

    def test_renommer_supprime_l_ancien_nom(self, qtbot, contexte):
        g = contexte()
        g.add_or_update(TableTemplate(name="Bornier Keolis", columns=["A", "B"]))
        e = _editeur_sur(qtbot, g.get("Bornier Keolis"), g, "Bornier Keolis")
        e.champ_nom.setText("Bornier Keolis v2")
        ok, _msg = e.enregistrer()
        assert ok
        noms = {m.name for m in contexte().all()}
        assert "Bornier Keolis v2" in noms
        assert "Bornier Keolis" not in noms          # un seul des deux, pas de doublon


class TestVerificationContenu:
    """Retouche 2E A3 : la vérification porte sur le contenu, pas seulement le nom."""

    def test_echec_sur_type_existant_detecte_par_le_contenu(self, qtbot, contexte):
        g = contexte()
        g.add_or_update(TableTemplate(name="Type X", columns=["ANCIEN"]))
        e = _editeur_sur(qtbot, g.get("Type X"), g, "Type X")
        e.champ_colonnes.setPlainText("NOUVEAU = 30")
        e._gestionnaire.add_or_update = lambda _t: None   # écriture avalée (comme save())
        ok, message = e.enregistrer()
        assert ok is False                                # ancien contenu relu ≠ voulu
        assert message
        assert contexte().get("Type X").columns == ["ANCIEN"]   # rien n'a changé


class TestSupprimer:
    """Retouche 2E A2 : Supprimer sur type utilisateur seulement, confirmation nommant le type."""

    def test_bouton_desactive_sur_une_copie_de_livre(self, qtbot, contexte):
        g = contexte()
        e = _editeur_sur(qtbot, g.get("Bornier standard"), g, None)
        assert e.bouton_supprimer.isEnabled() is False

    def test_supprime_un_type_utilisateur_et_nomme_la_confirmation(self, qtbot, contexte):
        g = contexte()
        g.add_or_update(TableTemplate(name="Type U", columns=["A"]))
        e = _editeur_sur(qtbot, g.get("Type U"), g, "Type U")
        assert e.bouton_supprimer.isEnabled() is True
        vus = []
        ok, _msg = e.supprimer(confirmer=lambda nom: vus.append(nom) or True)
        assert ok is True
        assert vus == ["Type U"]                          # la confirmation nomme le type
        assert "Type U" not in {m.name for m in contexte().all()}

    def test_annuler_garde_le_type(self, qtbot, contexte):
        g = contexte()
        g.add_or_update(TableTemplate(name="Type U", columns=["A"]))
        e = _editeur_sur(qtbot, g.get("Type U"), g, "Type U")
        ok, _msg = e.supprimer(confirmer=lambda _nom: False)
        assert ok is False
        assert "Type U" in {m.name for m in contexte().all()}

    def test_bak_avant_suppression(self, qtbot, contexte, tmp_path):
        g = contexte()
        g.add_or_update(TableTemplate(name="Type U", columns=["A"]))   # écrit le fichier
        e = _editeur_sur(qtbot, g.get("Type U"), g, "Type U")
        e.supprimer(confirmer=lambda _nom: True)
        assert (tmp_path / "templates.json.bak").exists()
