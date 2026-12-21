"""Étape 2c — carte « Dossier » : champs générés depuis le gabarit, round-trip remplir/champs.

Les fonctions pures (attributs_gabarit, reprendre_dossier) sont testées dans test_dossier_plans ;
ici on vérifie le widget Qt : génération des champs du 133 depuis le gabarit, et que remplir()
puis champs() rendent les mêmes valeurs (indices, historique, folios). Données fabriquées.
"""
import pytest

pytest.importorskip("PySide6")
ezdxf = pytest.importorskip("ezdxf")

from PySide6.QtWidgets import QApplication  # noqa: E402

from trios_qt import reglages, theme  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.carte_dossier import CarteDossier  # noqa: E402
from trios_qt.fenetre import FenetrePrincipale  # noqa: E402


def _gabarit_133(tmp_path):
    doc = ezdxf.new("R2010")
    bloc = doc.blocks.new("133_cartouche_transpole")
    for i, tag in enumerate(["TITRE", "REF_PRINC", "REV", "NBPAGES"]):
        bloc.add_attdef(tag, (0, i * 3), text="")
    chemin = tmp_path / "gab.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


@pytest.fixture
def carte(qtbot):
    creer_application([])

    def _fabrique(gabarit="", nb_plans=0):
        c = CarteDossier(gabarit, nb_plans)
        qtbot.addWidget(c)
        return c
    return _fabrique


def test_champs_133_depuis_gabarit(carte, tmp_path):
    c = carte(_gabarit_133(tmp_path))
    # champs présents dans le 133 (ref, revision), titre saisi à part, NBPAGES calculé exclu
    assert "ref" in c._editeurs_133 and "revision" in c._editeurs_133
    assert "titre" not in c._editeurs_133 and "nbpages" not in c._editeurs_133


def test_remplir_puis_champs_round_trip(carte):
    c = carte(nb_plans=0)
    src = {"titre": "BASSE TENSION TUNNEL",
           "cartouche_133": {"ref": "P1B.C.PRE.ECL.204.037", "revision": "B"},
           "indice_garde": "B", "indice_sommaire": "A",
           "historique": [{"edition": "B", "date": "21/07/2026", "texte": "Mise à jour"}],
           "folios": [{"designation": "IMPLANTATION TUNNEL", "indice": "A"}]}
    c.remplir(src)
    out = c.champs()
    assert out["titre"] == "BASSE TENSION TUNNEL"
    assert out["cartouche_133"]["ref"] == "P1B.C.PRE.ECL.204.037"
    assert out["cartouche_133"]["revision"] == "B"
    assert out["ref_principal"] == "P1B.C.PRE.ECL.204.037"
    assert out["indice_garde"] == "B" and out["indice_sommaire"] == "A"
    assert out["historique"] == [{"edition": "B", "date": "21/07/2026", "texte": "Mise à jour"}]
    assert out["folios"] == [{"designation": "IMPLANTATION TUNNEL", "indice": "A"}]


def test_definir_nb_plans(carte):
    c = carte(nb_plans=1)
    c.definir_nb_plans(3)
    assert len(c._folios_rows) == 3


def test_reglages_gabarit_persiste(qtbot, tmp_path):
    reglages.configurer_pour_tests(tmp_path)
    creer_application([])
    from trios_qt.page_reglages import PageReglages
    pr = PageReglages()
    qtbot.addWidget(pr)
    assert hasattr(pr, "champ_gabarit")
    pr.champ_gabarit.setText(str(tmp_path / "g.dxf"))
    pr.champ_gabarit.editingFinished.emit()
    assert reglages.lire_gabarit() == str(tmp_path / "g.dxf")
    reglages.configurer_pour_tests(None)


def test_champs_lisibles_dans_la_fenetre(qtbot, tmp_path):
    # Dans la fenêtre principale, chaque champ de la carte a au moins la hauteur d'un champ de
    # Réglages (sinon le texte est coupé) ; la carte défile si la fenêtre est petite.
    reglages.configurer_pour_tests(tmp_path)
    app = creer_application([])
    theme.appliquer_theme(app)
    f = FenetrePrincipale()
    qtbot.addWidget(f)
    f.setFixedSize(1200, 760)       # fenêtre volontairement courte
    f.show()
    qtbot.waitExposed(f)
    f.aller_a("reglages")
    QApplication.processEvents()
    h_ref = f.page_reglages.champ_cle.height()
    f.aller_a("plans")
    QApplication.processEvents()
    QApplication.processEvents()
    carte = f.page_plans.carte_dossier
    champs = list(carte._editeurs_133.values()) + [carte.champ_titre,
                                                   carte.champ_indice_garde]
    for e in champs:
        assert e.height() >= h_ref
