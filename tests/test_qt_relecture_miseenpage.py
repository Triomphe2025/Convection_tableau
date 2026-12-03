"""Retouches 2D-bis (point 3) — mise en page de l'écran Relecture, par l'écran.

À 1360x880 avec des valeurs de 40 caractères, le bouton Enregistrer, le zoom et la case « Retenir
dans le lexique » restent dans la fenêtre ; les libellés de boutons sont abrégés (« … ») avec la
valeur complète en infobulle. La pastille orange et le retour à la ligne de la liste sont vérifiés
par capture. Point FABRIQUÉ.
"""
import json

import pytest

pytest.importorskip("PySide6")

import relecture_modele as rm  # noqa: E402
from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_relecture import PageRelecture, _abreger  # noqa: E402


def _relecture(tmp_path, valeur, suggestion):
    pj = tmp_path / "doc_points.json"
    pj.write_text(json.dumps({
        "version": 1, "document": "DOC", "excel": str(tmp_path / "x.xlsx"),
        "modele": "Bornier standard",
        "points": [{"id": "C3", "etat": "a_voir", "sorte": "qualite", "cellule_excel": "C3",
                    "valeur": valeur, "suggestion": suggestion, "colonne": "SIGNAL", "page": 24,
                    "page_imprimee": "24", "bornier": "AG16R", "raison": "diffère",
                    "confiance": 96, "zone": None}]}, ensure_ascii=False), encoding="utf-8")
    return rm.Relecture(pj)


@pytest.fixture
def page(qtbot, tmp_path):
    creer_application([])

    def _fabrique(valeur="KGCB16", suggestion="KGBG16"):
        p = PageRelecture()
        qtbot.addWidget(p)
        p.setFixedSize(1360, 880)      # taille fixe : la fenêtre ne s'agrandit pas pour tricher
        p.definir_relecture(_relecture(tmp_path, valeur, suggestion))
        p.liste.setCurrentRow(0)
        p.show()
        qtbot.waitExposed(p)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        return p
    return _fabrique


class TestAbreger:

    def test_valeur_courte_inchangee(self):
        assert _abreger("KGCB16") == "KGCB16"

    def test_valeur_longue_tronquee_avec_points(self):
        court = _abreger("A" * 40)
        assert court.endswith("…")
        assert len(court) <= 21               # ~20 caractères + « … »


class TestLibelles:

    def test_libelle_abrege_valeur_complete_en_infobulle(self, page):
        p = page(valeur="A" * 40, suggestion="B" * 40)
        assert "A" * 40 not in p.bouton_garder.text()      # abrégé dans le libellé
        assert "…" in p.bouton_garder.text()
        assert "A" * 40 in p.bouton_garder.toolTip()        # complet en infobulle
        assert "B" * 40 in p.bouton_remplacer.toolTip()


class TestMiseEnPage:

    def _dans_la_fenetre(self, p, w):
        from PySide6.QtCore import QPoint
        coin = w.mapTo(p, QPoint(w.width(), w.height()))
        return w.isVisibleTo(p) and 0 <= coin.x() <= p.width() and coin.y() <= p.height()

    def test_largeur_des_boutons_bornee_quelle_que_soit_la_valeur(self, page):
        # La troncature borne la largeur : une valeur de 40 et une de 120 donnent le même bouton
        # (sinon un libellé long fait grossir la rangée et pousse la case hors de la fenêtre).
        w40 = page(valeur="A" * 40, suggestion="B" * 40).bouton_garder.sizeHint().width()
        w120 = page(valeur="A" * 120, suggestion="B" * 120).bouton_garder.sizeHint().width()
        assert w120 == w40

    def test_enregistrer_zoom_et_case_restent_dans_la_fenetre(self, page):
        p = page(valeur="A" * 40, suggestion="B" * 40)
        assert self._dans_la_fenetre(p, p.bouton_enregistrer)
        assert self._dans_la_fenetre(p, p.case_lexique)
        assert self._dans_la_fenetre(p, p.bouton_plus)
