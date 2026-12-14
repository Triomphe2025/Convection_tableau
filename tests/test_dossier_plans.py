"""Phase Qualité Plans étape 2a — assemblage d'un dossier depuis un gabarit (cad/dossier_plans).

Gabarit et plans FABRIQUÉS (le vrai gabarit est hors git). Vérifie : échelle de fenêtre lue sur
le gabarit, une présentation A3 par plan (cadre + fenêtre cadrée + cartouche rempli), plans posés
côte à côte dans le modelspace, audit ezdxf propre.
"""
import pytest

ezdxf = pytest.importorskip("ezdxf")

from cad import dossier_plans as dp  # noqa: E402

ECHELLE = 0.25
CART = "136_cartouche_transpole"


def _gabarit_fab(tmp_path):
    doc = ezdxf.new("R2010")
    cadre = doc.blocks.new("CadreA3-h")
    cadre.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    cart = doc.blocks.new(CART)
    cart.add_lwpolyline([(0, 0), (180, 0), (180, 40), (0, 40)], close=True)
    for tag, pos in [("FOLIO", (2, 2)), ("INDICE", (2, 10)), ("TITRE_DOCUMENT", (2, 18)),
                     ("REF_FOURNISSEUR", (2, 26)), ("REF_PRINCIPAL", (2, 34))]:
        cart.add_attdef(tag, pos)
    for nom, vc in (("002", (500, 600)), ("003", (1500, 600))):
        lay = doc.layouts.new(nom)
        lay.add_viewport(center=(210, 150), size=(380, 263),
                         view_center_point=vc, view_height=263 / ECHELLE)
        lay.add_blockref(CART, (330, 10))
    chemin = tmp_path / "gabarit.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_fab(tmp_path, nom, x0):
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_line((x0, 0), (x0 + 300, 0))
    m.add_line((x0, 0), (x0, 150))
    m.add_circle((x0 + 150, 75), 20)
    chemin = tmp_path / nom
    doc.saveas(str(chemin))
    return str(chemin)


def _assembler(tmp_path):
    gab = _gabarit_fab(tmp_path)
    plans = [_plan_fab(tmp_path, "p1.dxf", 0), _plan_fab(tmp_path, "p2.dxf", 1000)]
    champs = {"titre": "BASSE TENSION TUNNEL", "ref_principal": "P1B.C.PRE.ECL.204.037",
              "folios": [{"indice": "A"}, {"indice": "B"}]}
    sortie = tmp_path / "dossier.dxf"
    dp.assembler_dossier(plans, gab, champs, str(sortie))
    return ezdxf.readfile(str(sortie))


class TestLireEchelle:

    def test_echelle_lue_du_gabarit(self, tmp_path):
        doc = ezdxf.readfile(_gabarit_fab(tmp_path))
        assert abs(dp.lire_echelle_vue(doc) - ECHELLE) < 1e-6


class TestAssembler:

    def test_une_presentation_par_plan(self, tmp_path):
        doc = _assembler(tmp_path)
        noms = [la.name for la in doc.layouts]
        assert "002" in noms and "003" in noms

    def test_folio_cadre_viewport_cartouche_rempli(self, tmp_path):
        doc = _assembler(tmp_path)
        lay = doc.layouts.get("002")
        types = [e.dxftype() for e in lay]
        assert "VIEWPORT" in types
        cadres = [e for e in lay if e.dxftype() == "INSERT" and e.dxf.name == "CadreA3-h"]
        assert cadres, "cadre A3 absent"
        carts = [e for e in lay if e.dxftype() == "INSERT" and e.dxf.name == CART]
        assert carts, "cartouche absent"
        attrs = {a.dxf.tag: a.dxf.text for a in carts[0].attribs}
        assert attrs.get("FOLIO") == "002"
        assert attrs.get("INDICE") == "A"
        assert attrs.get("TITRE_DOCUMENT") == "BASSE TENSION TUNNEL"
        assert attrs.get("REF_PRINCIPAL") == "P1B.C.PRE.ECL.204.037"

    def test_echelle_du_viewport(self, tmp_path):
        doc = _assembler(tmp_path)
        vp = next(e for e in doc.layouts.get("003") if e.dxftype() == "VIEWPORT"
                  and e.dxf.view_height)
        assert abs(e_echelle(vp) - ECHELLE) < 1e-3

    def test_plans_cote_a_cote_dans_modelspace(self, tmp_path):
        doc = _assembler(tmp_path)
        refs = [e for e in doc.modelspace() if e.dxftype() == "INSERT"
                and e.dxf.name.startswith("PLAN_")]
        assert len(refs) == 2
        xs = sorted(e.dxf.insert.x for e in refs)
        assert xs[1] - xs[0] > 300        # décalés (pas superposés)

    def test_audit_propre_et_relecture(self, tmp_path):
        doc = _assembler(tmp_path)
        audit = doc.audit()
        assert len(audit.errors) == 0


def e_echelle(vp):
    return vp.dxf.height / vp.dxf.view_height
