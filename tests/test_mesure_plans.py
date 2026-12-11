"""Phase Qualité Plans étape 1 — banc de mesure (outils/mesure_plans.py).

Données fabriquées (les vrais plans sont hors git). Méthode validée : caler la RÉFÉRENCE sur le
SCAN par similitude sans réflexion, qualité du calage toujours rapportée (RMS mm + % de traits de
la référence sur l'encre du scan), refus sous 80 % ou si réflexion ; repli calage.json (3 paires).
"""
import json
import math

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
ezdxf = pytest.importorskip("ezdxf")

from outils import mesure_plans as mp  # noqa: E402


# ── Fabrications ──────────────────────────────────────────────────────────
def _doc_lignes(lignes, calque="GEOMETRIE"):
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for (x1, y1), (x2, y2) in lignes:
        msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": calque})
    return doc


class TestEntitesDuMsp:

    def test_normalise_types_et_calques(self):
        doc = ezdxf.new("R2010")
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "GEOMETRIE"})
        msp.add_circle((5, 5), 2, dxfattribs={"layer": "0"})
        mt = msp.add_mtext("PM 805")
        mt.dxf.insert = (3, 4)
        doc.blocks.new("EP")
        msp.add_blockref("EP", (7, 8))
        ents = mp._entites_du_msp(msp)
        par_type = {e["type"] for e in ents}
        assert {"LINE", "CIRCLE", "MTEXT", "INSERT"} <= par_type
        ligne = next(e for e in ents if e["type"] == "LINE")
        assert ligne["layer"] == "GEOMETRIE"
        assert ligne["points"] is not None and len(ligne["points"]) >= 2
        mtext = next(e for e in ents if e["type"] == "MTEXT")
        assert "PM 805" in mtext["texte"]
        bloc = next(e for e in ents if e["type"] == "INSERT")
        assert bloc["nom"] == "EP"


class TestBandes:

    def test_trois_amas_donnent_trois_bandes_de_haut_en_bas(self):
        ents = []
        for y0 in (0, 1000, 2000):          # trois amas séparés par de grands trous
            for dy in range(5):
                ents.append({"type": "LINE", "centre": (0.0, y0 + dy),
                             "points": np.array([[0.0, y0 + dy]])})
        bds = mp.bandes(ents, n=3)
        assert len(bds) == 3
        # Triées de haut (plus grand y) en bas.
        assert bds[0][0] > bds[1][0] > bds[2][0]
        # La bande du haut encadre l'amas 2000, celle du bas l'amas 0.
        assert bds[0][0] <= 2000 <= bds[0][1]
        assert bds[2][0] <= 0 <= bds[2][1]


class TestNormaliserTexte:

    def test_majuscule_et_espaces(self):
        assert mp.normaliser_texte("pm  805") == "PM 805"

    def test_retire_codes_mtext(self):
        assert mp.normaliser_texte("\\A1;PM 805") == "PM 805"
        assert mp.normaliser_texte("{\\fArial|b0;PM 823.9974}") == "PM 823.9974"


class TestEstPm:

    def test_reconnait_pm(self):
        assert mp.est_pm("PM 805") is True
        assert mp.est_pm("PM 823.9974") is True

    def test_rejette_non_pm(self):
        assert mp.est_pm("4x2.5 K25") is False
        assert mp.est_pm("") is False


class TestDensifier:

    def test_pas_regulier(self):
        pts = mp.densifier(np.array([[0.0, 0.0], [10.0, 0.0]]), pas=1.0)
        assert len(pts) >= 10
        d = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        assert d.max() <= 1.001


class TestSimilitude:

    def test_recupere_echelle_rotation_translation(self):
        src = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [2.0, 3.0]])
        s, th = 2.0, math.radians(30)
        R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
        t = np.array([5.0, -3.0])
        dst = (s * src @ R.T) + t
        sim = mp.similitude_depuis_paires(src, dst)
        assert abs(sim["s"] - 2.0) < 1e-6
        assert np.allclose(sim["R"], R, atol=1e-6)
        assert np.allclose(sim["t"], t, atol=1e-6)
        assert np.linalg.det(sim["R"]) > 0        # rotation propre, pas de réflexion

    def test_appliquer_retrouve_dst(self):
        src = np.array([[0.0, 0.0], [1.0, 2.0], [3.0, 1.0]])
        sim = {"s": 1.5, "R": np.eye(2), "t": np.array([2.0, 4.0])}
        out = mp.appliquer_similitude(sim, src)
        assert np.allclose(out, 1.5 * src + np.array([2.0, 4.0]))


class TestReflexion:

    def test_rotation_propre_non_reflexion(self):
        th = math.radians(40)
        R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
        assert mp.est_reflexion(R) is False

    def test_miroir_detecte(self):
        assert mp.est_reflexion(np.array([[1.0, 0.0], [0.0, -1.0]])) is True


class TestVerdictCalageAuto:

    def test_etendue_relative_point_effondre(self):
        polys = [np.array([[100.0, 100.0], [101.0, 101.0]])]   # réf calée réduite à un point
        assert mp.etendue_relative(polys, 1000, 1000) < 0.05

    def test_etendue_relative_plein_cadre(self):
        polys = [np.array([[20.0, 20.0], [980.0, 980.0]])]
        assert mp.etendue_relative(polys, 1000, 1000) > 0.8

    def test_verdict_bon_calage(self):
        ok, _ = mp.verdict_calage_auto({"inliers": 40, "inliers_flip": 10, "reflexion": False},
                                       etendue_rel=0.9)
        assert ok is True

    def test_verdict_refuse_reflexion(self):
        ok, r = mp.verdict_calage_auto({"inliers": 40, "inliers_flip": 10, "reflexion": True},
                                       etendue_rel=0.9)
        assert ok is False and "réflexion" in r.lower()

    def test_verdict_refuse_ambigu_symetrie(self):
        ok, r = mp.verdict_calage_auto({"inliers": 55, "inliers_flip": 64, "reflexion": False},
                                       etendue_rel=0.9)
        assert ok is False and "ambig" in r.lower()

    def test_verdict_refuse_etendue_faible(self):
        ok, r = mp.verdict_calage_auto({"inliers": 40, "inliers_flip": 10, "reflexion": False},
                                       etendue_rel=0.02)
        assert ok is False


class TestCouverture:

    def _masque_trait_horizontal(self):
        m = np.zeros((100, 100), dtype=np.uint8)
        m[48:52, 10:90] = 255        # trait d'encre épais, ligne ~50
        return m

    def test_points_sur_encre_couverts(self):
        m = self._masque_trait_horizontal()
        pts = np.array([[x, 50.0] for x in range(15, 85)])
        pct = mp.couverture(pts, m, scale_mm_px=0.1, tol_mm=1.0)   # tol 1mm = 10 px
        assert pct > 0.95

    def test_points_loin_non_couverts(self):
        m = self._masque_trait_horizontal()
        pts = np.array([[x, 10.0] for x in range(15, 85)])        # ~40 px au-dessus
        pct = mp.couverture(pts, m, scale_mm_px=0.1, tol_mm=1.0)
        assert pct < 0.05


class TestRms:

    def test_calage_parfait_rms_nul(self):
        src = np.array([[0.0, 0.0], [1.0, 1.0], [2.0, 0.0]])
        sim = {"s": 1.0, "R": np.eye(2), "t": np.zeros(2)}
        assert mp.rms_mm(src, src, sim, scale_mm_px=1.0) < 1e-9

    def test_decalage_connu(self):
        src = np.array([[0.0, 0.0], [2.0, 0.0]])
        dst = src + np.array([3.0, 0.0])          # 3 px de décalage constant
        sim = {"s": 1.0, "R": np.eye(2), "t": np.zeros(2)}
        assert abs(mp.rms_mm(src, dst, sim, scale_mm_px=2.0) - 6.0) < 1e-6  # 3 px × 2 mm/px


class TestScoresEntites:

    def test_comptes_par_type_et_calque(self):
        doc = _doc_lignes([((0, 0), (1, 0)), ((0, 1), (1, 1))])
        doc.modelspace().add_circle((0, 0), 1, dxfattribs={"layer": "0"})
        ents = mp._entites_du_msp(doc.modelspace())
        sc = mp.scores_entites(ents)
        assert sc["types"]["LINE"] == 2
        assert sc["types"]["CIRCLE"] == 1
        assert sc["calques"]["GEOMETRIE"] == 2


# ── Intégration mesurer() via repli calage.json (déterministe, sans ORB) ────
class _ScanFab:
    """Scan fabriqué : trait en L + calage.json identité ref_mm → scan_px."""

    def __init__(self, tmp_path):
        self.h, self.w, self.scale = 200, 200, 1.0
        img = np.full((self.h, self.w), 255, np.uint8)
        # Traits ASYMÉTRIQUES en y (pour que l'inversion de y compte) : horizontal près du haut
        # (ligne 40) et vertical de la ligne 30 à 120.
        img[37:43, 20:180] = 0
        img[30:120, 97:103] = 0
        self.scan = str(tmp_path / "scan.png")
        import cv2
        cv2.imwrite(self.scan, img)
        # Référence (mm) numériquement = pixels du scan ; calage.json = identité.
        self.ref = str(tmp_path / "ref.dxf")
        doc = _doc_lignes([((20, 40), (180, 40)), ((100, 30), (100, 120))])
        doc.saveas(self.ref)
        paires = [[[20, 40], [20, 40]], [[180, 40], [180, 40]], [[100, 120], [100, 120]]]
        self.calage = str(tmp_path / "calage.json")
        with open(self.calage, "w", encoding="utf-8") as f:
            json.dump({"paires_ref_scan": paires}, f)

    def produit(self, tmp_path, couvrant=True):
        """DXF produit dans le repère du scan (x_mm=px, y_mm=h-py) ; couvre les traits du scan."""
        doc = ezdxf.new("R2010")
        msp = doc.modelspace()
        if couvrant:
            msp.add_lwpolyline([(x, self.h - 40) for x in range(20, 181, 2)],
                               dxfattribs={"layer": "GEOMETRIE"})
            msp.add_lwpolyline([(100, self.h - py) for py in range(30, 121, 2)],
                               dxfattribs={"layer": "GEOMETRIE"})
        chemin = str(tmp_path / "produit.dxf")
        doc.saveas(chemin)
        return chemin


class TestMesurerIntegration:

    def test_calage_json_identite_non_refuse_et_couvre(self, tmp_path):
        f = _ScanFab(tmp_path)
        res = mp.mesurer(f.produit(tmp_path, couvrant=True), f.ref, f.scan,
                         bande_index=0, calage_json=f.calage, scale=1.0,
                         dossier_mesures=str(tmp_path / "mes"),
                         dossier_preuves=str(tmp_path / "preuves"))
        assert res["refuse"] is False, res.get("raison")
        assert res["couverture_calage"] >= 0.8
        assert res["couverture_traits"] >= 0.8
        assert res["textes_pct"] == 0.0            # produit sans MTEXT

    def test_preuve_png_ecrite(self, tmp_path):
        f = _ScanFab(tmp_path)
        res = mp.mesurer(f.produit(tmp_path), f.ref, f.scan, bande_index=0, scale=1.0,
                         calage_json=f.calage, dossier_mesures=str(tmp_path / "mes"),
                         dossier_preuves=str(tmp_path / "preuves"))
        from pathlib import Path
        assert Path(res["preuve_png"]).exists()

    def test_json_date_ecrit(self, tmp_path):
        f = _ScanFab(tmp_path)
        res = mp.mesurer(f.produit(tmp_path), f.ref, f.scan, bande_index=0, scale=1.0,
                         calage_json=f.calage, dossier_mesures=str(tmp_path / "mes"),
                         dossier_preuves=str(tmp_path / "preuves"))
        from pathlib import Path
        assert Path(res["mesure_json"]).exists()

    def test_produit_vide_couverture_nulle(self, tmp_path):
        f = _ScanFab(tmp_path)
        res = mp.mesurer(f.produit(tmp_path, couvrant=False), f.ref, f.scan,
                         bande_index=0, calage_json=f.calage, scale=1.0,
                         dossier_mesures=str(tmp_path / "mes"),
                         dossier_preuves=str(tmp_path / "preuves"))
        assert res["refuse"] is False             # calage ref↔scan reste bon
        assert res["couverture_traits"] == 0.0

    def test_scan_blanc_refuse(self, tmp_path):
        f = _ScanFab(tmp_path)
        import cv2
        cv2.imwrite(f.scan, np.full((f.h, f.w), 255, np.uint8))   # aucune encre
        res = mp.mesurer(f.produit(tmp_path), f.ref, f.scan, bande_index=0, scale=1.0,
                         calage_json=f.calage, dossier_mesures=str(tmp_path / "mes"),
                         dossier_preuves=str(tmp_path / "preuves"))
        assert res["refuse"] is True
        assert "calage" in res["raison"].lower() or "80" in res["raison"]
