"""Phase Qualité Plans étape 1 — banc de mesure (outils/mesure_plans.py).

Données fabriquées (les vrais plans sont hors git). Méthode validée : caler la RÉFÉRENCE sur le
SCAN par similitude sans réflexion, qualité du calage toujours rapportée (RMS mm + % de traits de
la référence sur l'encre du scan), refus sous 80 % ou si réflexion ; repli calage.json (3 paires).
"""
import json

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


class TestApparierTextes:
    """Appariement honnête : forme normalisée identique ET position ≤ tol, un pour un."""

    def test_meme_texte_dans_tolerance_apparie(self):
        refs = [{"t": "PM 805", "p": (0.0, 0.0)}]
        prods = [{"t": "PM 805", "p": (0.0, 10.0)}]
        app, used = mp.apparier_textes(refs, prods, tol=12.0)
        assert app == [(0, 0)]
        assert used == {0}

    def test_position_hors_tolerance_non_appariee(self):
        refs = [{"t": "PM 805", "p": (0.0, 0.0)}]
        prods = [{"t": "PM 805", "p": (0.0, 100.0)}]
        app, used = mp.apparier_textes(refs, prods, tol=12.0)
        assert app == []
        assert used == set()

    def test_texte_different_non_apparie(self):
        refs = [{"t": "PM 805", "p": (0.0, 0.0)}]
        prods = [{"t": "PM 806", "p": (0.0, 0.0)}]
        app, _ = mp.apparier_textes(refs, prods, tol=12.0)
        assert app == []

    def test_un_texte_produit_sert_une_fois(self):
        # Deux réfs identiques proches, un seul texte produit : une seule appariée (la + proche).
        refs = [{"t": "EP", "p": (0.0, 0.0)}, {"t": "EP", "p": (0.0, 5.0)}]
        prods = [{"t": "EP", "p": (0.0, 1.0)}]
        app, used = mp.apparier_textes(refs, prods, tol=12.0)
        assert len(app) == 1
        assert app[0] == (0, 0)          # la référence la plus proche du texte produit
        assert used == {0}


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


class TestAffineDepuisPaires:

    def test_affine_avec_inversion_y(self):
        # px = 5·X + 100 ; py = −5·Y + 200 : l'inversion de y (réflexion) doit être conservée.
        src = [[0.0, 0.0], [10.0, 0.0], [0.0, 10.0]]
        dst = [[100.0, 200.0], [150.0, 200.0], [100.0, 150.0]]
        M = mp.affine_depuis_paires(src, dst)
        out = mp._appliquer_affine(M, [[0.0, 0.0], [10.0, 10.0]])
        assert np.allclose(out[0], [100.0, 200.0], atol=1e-6)
        assert np.allclose(out[1], [150.0, 150.0], atol=1e-6)
        assert np.linalg.det(M[:, :2]) < 0        # réflexion ref(y haut) → scan(y bas) conservée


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


class TestCalerCorrelation:

    def _ref_et_scan(self, S, Tx, Ty, w=900, h=760):
        import cv2
        segs = [((10, 10), (90, 10)), ((10, 10), (10, 70)),
                ((10, 40), (60, 40)), ((90, 10), (70, 60))]      # forme asymétrique en x et y
        polys = [np.array([[a[0], a[1]], [b[0], b[1]]], float) for a, b in segs]
        img = np.full((h, w), 255, np.uint8)
        for a, b in segs:                                        # scan : px=S·X+Tx, py=−S·Y+Ty
            cv2.line(img, (int(S * a[0] + Tx), int(-S * a[1] + Ty)),
                     (int(S * b[0] + Tx), int(-S * b[1] + Ty)), 0, 3)
        return polys, img

    def test_recupere_echelle_connue(self):
        S = 7.0
        polys, scan = self._ref_et_scan(S, Tx=100, Ty=620)
        Mcal, diag = mp.caler_par_correlation(polys, scan)
        assert Mcal is not None
        assert abs(diag["scale"] - S) / S < 0.12                 # échelle retrouvée
        # Un point de référence connu doit retomber sur sa position réelle du scan (±~1,5 pas).
        cible = np.array([S * 50 + 100, -S * 40 + 620])
        obtenu = mp._appliquer_affine(Mcal, [[50.0, 40.0]])[0]
        assert np.linalg.norm(obtenu - cible) < 12.0

    def test_reference_plus_large_que_le_scan(self):
        # Référence large (X 10..200) débordant d'un scan étroit (800 px) : au bon s, le gabarit
        # dépasse l'image → sans padding, matchTemplate ne peut pas l'essayer.
        import cv2
        S, Tx, Ty = 7.0, 60, 550
        segs = [((10, 10), (130, 10)), ((10, 10), (10, 70)),
                ((10, 40), (110, 40)), ((130, 10), (112, 60))]
        polys = [np.array([[a[0], a[1]], [b[0], b[1]]], float) for a, b in segs]
        scan = np.full((600, 800), 255, np.uint8)        # étroit : la droite de la réf sort
        for a, b in segs:
            cv2.line(scan, (int(S * a[0] + Tx), int(-S * a[1] + Ty)),
                     (int(S * b[0] + Tx), int(-S * b[1] + Ty)), 0, 3)
        Mcal, diag = mp.caler_par_correlation(polys, scan)
        assert Mcal is not None
        assert abs(diag["scale"] - S) / S < 0.15
        cible = np.array([S * 30 + Tx, -S * 40 + Ty])     # point du côté gauche, visible
        obtenu = mp._appliquer_affine(Mcal, [[30.0, 40.0]])[0]
        assert np.linalg.norm(obtenu - cible) < 14.0


class TestScoresEntites:

    def test_comptes_par_type_et_calque(self):
        doc = _doc_lignes([((0, 0), (1, 0)), ((0, 1), (1, 1))])
        doc.modelspace().add_circle((0, 0), 1, dxfattribs={"layer": "0"})
        ents = mp._entites_du_msp(doc.modelspace())
        sc = mp.scores_entites(ents)
        assert sc["types"]["LINE"] == 2
        assert sc["types"]["CIRCLE"] == 1
        assert sc["calques"]["GEOMETRIE"] == 2


class TestComparerZones:
    """La référence ne sert qu'à mesurer : écart zone détectée (plan seul) ↔ zone de référence."""

    def test_zones_identiques_recouvrement_plein(self):
        d = mp.comparer_zones((0, 0, 100, 50), (0, 0, 100, 50))
        assert d["iou"] == 1.0
        assert d["ecart_gauche"] == 0 and d["ecart_droite"] == 0

    def test_ecarts_signes_par_cote(self):
        # détectée plus étroite à droite, plus basse : écarts signés attendus
        d = mp.comparer_zones((10, 0, 90, 60), (0, 0, 120, 50))
        assert d["ecart_gauche"] == 10        # bord gauche 10 mm plus à droite
        assert d["ecart_droite"] == -30       # bord droit 30 mm plus à gauche (moins de vide)
        assert d["ecart_haut"] == 10
        assert 0.0 < d["iou"] < 1.0

    def test_zones_disjointes_recouvrement_nul(self):
        d = mp.comparer_zones((0, 0, 10, 10), (100, 100, 110, 110))
        assert d["iou"] == 0.0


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

    def test_textes_faux_et_position(self, tmp_path):
        # Réf : PM 805 @(30,40) et EP @(150,40). Produit : PM 805 au même endroit (apparié),
        # EP posé ailleurs (aucune réf EP là → faux). Scale=1, calage identité, y inversé (h=200).
        f = _ScanFab(tmp_path)
        rd = ezdxf.readfile(f.ref)
        rmsp = rd.modelspace()
        rmsp.add_mtext("PM 805").dxf.insert = (30, 40)
        rmsp.add_mtext("EP").dxf.insert = (150, 40)
        rd.saveas(f.ref)
        pd = ezdxf.new("R2010")
        pmsp = pd.modelspace()
        pmsp.add_lwpolyline([(x, f.h - 40) for x in range(20, 181, 2)],
                            dxfattribs={"layer": "GEOMETRIE"})
        pmsp.add_lwpolyline([(100, f.h - py) for py in range(30, 121, 2)],
                            dxfattribs={"layer": "GEOMETRIE"})
        pmsp.add_mtext("PM 805").dxf.insert = (30, f.h - 40)     # → px (30,40) = réf PM 805
        pmsp.add_mtext("EP").dxf.insert = (30, f.h - 40)         # → px (30,40) : pas de réf EP ici
        chemin = str(tmp_path / "produit_txt.dxf")
        pd.saveas(chemin)
        bds = mp.bandes(mp.charger_entites(f.ref), n=3)
        bidx = next(i for i, (lo, hi) in enumerate(bds) if lo <= 40 <= hi)
        res = mp.mesurer(chemin, f.ref, f.scan, bande_index=bidx, calage_json=f.calage, scale=1.0,
                         dossier_mesures=str(tmp_path / "mes"),
                         dossier_preuves=str(tmp_path / "preuves"))
        assert res["refuse"] is False, res.get("raison")
        assert res["textes_ref"] == 2
        assert res["textes_apparies"] == 1
        assert res["textes_pct"] == 0.5
        assert res["pm_pct"] == 1.0                 # la seule réf PM est retrouvée
        assert res["textes_prod"] == 2
        assert res["textes_faux"] == 1
        assert res["textes_faux_pct"] == 0.5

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
