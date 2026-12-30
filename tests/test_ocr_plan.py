"""Tests de cad/ocr_plan.py : regroupement de zones, repère de lecture, motifs, entités TEXT.

Masques de texte fabriqués + fonction OCR injectée (``ocr_fn``) : aucun appel à Tesseract.
"""
import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from cad import ocr_plan           # noqa: E402
from cad.models import EntityKind  # noqa: E402


DPI = 200.0


def _mot_horizontal(img_h=400, img_w=400, y0=100, x0=50, n=4, haut=12, larg=6, pas=10):
    """Masque d'un mot horizontal : n lettres sur une ligne (pixels de texte = 255)."""
    m = np.zeros((img_h, img_w), dtype=np.uint8)
    for k in range(n):
        x = x0 + k * pas
        m[y0:y0 + haut, x:x + larg] = 255
    return m


def _image_grise(mask):
    """Image grise claire avec le texte en sombre, même taille que le masque."""
    img = np.full(mask.shape, 255, dtype=np.uint8)
    img[mask > 0] = 20
    return img


class TestRegrouperZones:

    def test_un_mot_horizontal_donne_une_zone(self):
        zones = ocr_plan.regrouper_zones(_mot_horizontal(), DPI)
        assert len(zones) == 1

    def test_mot_horizontal_angle_proche_de_zero(self):
        z = ocr_plan.regrouper_zones(_mot_horizontal(), DPI)[0]
        _, _, longueur, hauteur, angle = z["rect"]
        assert abs(angle) < 10.0
        assert longueur > hauteur          # la ligne court en largeur

    def test_deux_lignes_eloignees_donnent_deux_zones(self):
        m = _mot_horizontal(y0=100)
        m2 = _mot_horizontal(y0=300)
        zones = ocr_plan.regrouper_zones(np.maximum(m, m2), DPI)
        assert len(zones) == 2

    def test_mot_vertical_detecte_comme_vertical(self):
        # Lettres empilées verticalement : larges (12) et basses (6), espacées de 4 px
        m = np.zeros((400, 400), dtype=np.uint8)
        for k in range(4):
            y = 50 + k * 10
            m[y:y + 6, 200:212] = 255
        zones = ocr_plan.regrouper_zones(m, DPI)
        assert len(zones) == 1
        _, _, _, _, angle = zones[0]["rect"]
        assert abs(angle) > 45.0           # orientation verticale

    def test_zone_trop_haute_est_ecartee(self):
        # Bloc massif : la PETITE dimension (160 px ≈ 20 mm) dépasse le max (14 mm)
        m = np.zeros((400, 400), dtype=np.uint8)
        m[50:210, 100:260] = 255
        assert ocr_plan.regrouper_zones(m, DPI) == []

    def test_masque_vide_donne_liste_vide(self):
        assert ocr_plan.regrouper_zones(np.zeros((50, 50), dtype=np.uint8), DPI) == []


def _cfg_tirets(**over):
    """Copie des réglages PLANS_OCR_* utilisés par regrouper_zones, avec surcharges."""
    import types
    from config import Config
    noms = [n for n in dir(Config) if n.startswith("PLANS_OCR_")]
    ns = types.SimpleNamespace(**{n: getattr(Config, n) for n in noms})
    for k, v in over.items():
        setattr(ns, k, v)
    return ns


def _rangee_tirets(y0=100, x0=30, n=5, pas=86, ep=12, lo=72):
    """Rangée de tirets horizontaux alignés (trait mixte d'axe) : fins par rapport à leur longueur
    (ep≈1.5 mm, lo≈9 mm à 200 dpi) mais assez hauts pour former une zone valide si gardés."""
    m = np.zeros((400, 500), dtype=np.uint8)
    for k in range(n):
        x = x0 + k * pas
        m[y0:y0 + ep, x:x + lo] = 255
    return m


class TestTiretsAxe:

    def test_rangee_de_tirets_ecartee(self):
        # Avec l'écartement actif, les tirets d'axe ne produisent aucune zone de texte.
        zones = ocr_plan.regrouper_zones(_rangee_tirets(), DPI, _cfg_tirets())
        assert zones == []

    def test_tirets_gardes_si_desactive_forment_une_zone(self):
        # Preuve que ce sont bien les tirets qui créent la fausse zone : désactivé → zone présente.
        zones = ocr_plan.regrouper_zones(
            _rangee_tirets(), DPI, _cfg_tirets(PLANS_OCR_TIRETS_ECARTES=False))
        assert len(zones) >= 1

    def test_mot_conserve_a_cote_des_tirets(self):
        # Les tirets sont retirés, mais un vrai mot voisin garde sa zone.
        m = np.maximum(_rangee_tirets(y0=60), _mot_horizontal(img_h=400, img_w=500, y0=300))
        zones = ocr_plan.regrouper_zones(m, DPI, _cfg_tirets())
        assert len(zones) == 1

    def test_tiret_isole_non_aligne_conserve(self):
        # Un seul tiret (aucun partenaire colinéaire) n'est pas écarté : l'alignement est requis.
        import cv2
        m = np.zeros((400, 500), dtype=np.uint8)
        m[100:112, 40:112] = 255       # un tiret unique (candidat, mais sans partenaire aligné)
        tirets = ocr_plan._tirets_axe((m > 0).astype(np.uint8), DPI, _cfg_tirets())
        assert int(cv2.countNonZero(tirets)) == 0


class TestRectLecture:

    def test_rectangle_horizontal_inchange(self):
        cx, cy, lo, ha, ang = ocr_plan._rect_lecture(((5.0, 7.0), (30.0, 4.0), 0.0))
        assert (cx, cy) == (5.0, 7.0)
        assert lo == 30.0 and ha == 4.0 and ang == 0.0

    def test_rectangle_vertical_bascule_en_lecture(self):
        # Longue dimension verticale : on permute et on ajoute 90° → ligne horizontale
        cx, cy, lo, ha, ang = ocr_plan._rect_lecture(((0.0, 0.0), (4.0, 40.0), -90.0))
        assert lo == 40.0 and ha == 4.0
        assert ang == 0.0

    def test_angle_ramene_dans_intervalle(self):
        for ang in (-90.0, 135.0, 200.0):
            _, _, _, _, a = ocr_plan._rect_lecture(((0.0, 0.0), (10.0, 2.0), ang))
            assert -90.0 < a <= 90.0


class TestCoinInsertion:

    def test_coin_angle_zero(self):
        x, y = ocr_plan._coin_insertion(100.0, 50.0, 40.0, 10.0, 0.0)
        assert x == pytest.approx(80.0)    # cx - longueur/2
        assert y == pytest.approx(45.0)    # cy - hauteur/2

    def test_coin_angle_90(self):
        x, y = ocr_plan._coin_insertion(100.0, 50.0, 40.0, 10.0, 90.0)
        # u = (0,1), v = (-1,0) → x = cx + hauteur/2 ; y = cy - longueur/2
        assert x == pytest.approx(105.0)
        assert y == pytest.approx(30.0)


class TestMotifs:

    def test_est_pm(self):
        assert ocr_plan.est_pm("PM 805")
        assert ocr_plan.est_pm("pm823.9")
        assert not ocr_plan.est_pm("ABORD")
        assert not ocr_plan.est_pm("")

    def test_motif_connu(self):
        from config import Config
        motifs = Config.PLANS_OCR_MOTIFS
        assert ocr_plan.motif_connu("PM 805", motifs)
        assert not ocr_plan.motif_connu("805", motifs)      # \d{3} retiré : nombre à relire
        assert not ocr_plan.motif_connu("xy", motifs)
        assert not ocr_plan.motif_connu("", motifs)


class TestEntitesTexte:

    def _une_zone(self):
        m = _mot_horizontal()
        return m, _image_grise(m)

    def test_texte_sur_donne_une_entite_text(self):
        m, img = self._une_zone()
        ents, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("PM 805", 95.0))
        assert len(ents) == 1
        e = ents[0]
        assert e.kind == EntityKind.MTEXT      # posé en MTEXT, comme la référence
        assert e.layer == "TEXTE"
        assert e.geometry["text"] == "PM 805"
        assert e.confidence == pytest.approx(0.95)
        assert abs(e.geometry["angle"]) < 10.0
        assert e.geometry["size"] > 0.0
        assert a_relire == []

    def test_y_oriente_vers_le_haut(self):
        # Origine DXF en bas : un mot HAUT dans l'image doit donner un y PLUS GRAND qu'un mot BAS.
        haut = _mot_horizontal(y0=40)
        bas = _mot_horizontal(y0=340)
        lecture = lambda c: ("PM 805", 95.0)  # noqa: E731
        e_haut, _ = ocr_plan.entites_texte(
            haut, _image_grise(haut), DPI, haut.shape[0], ocr_fn=lecture)
        e_bas, _ = ocr_plan.entites_texte(
            bas, _image_grise(bas), DPI, bas.shape[0], ocr_fn=lecture)
        assert e_haut[0].geometry["y"] > e_bas[0].geometry["y"]

    def test_confiance_basse_inconnue_va_a_relire(self):
        # Lecture ≥ 3 caractères, peu sûre, inconnue : gardée (posée) ET listée « à relire ».
        m, img = self._une_zone()
        ents, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("xgz", 30.0))
        assert len(ents) == 1                      # le texte lu est gardé (≥ 3 car.)
        assert len(a_relire) == 1
        assert a_relire[0]["texte"] == "xgz"
        assert a_relire[0]["confiance"] == pytest.approx(30.0)

    def test_confiance_basse_mais_motif_connu_pas_a_relire(self):
        m, img = self._une_zone()
        ents, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("PM 12", 30.0))
        assert len(ents) == 1
        assert a_relire == []                      # motif PM corrobore

    def test_lecture_vide_aucune_entite_mais_a_relire(self):
        m, img = self._une_zone()
        ents, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("", 0.0))
        assert ents == []
        assert len(a_relire) == 1
        assert a_relire[0]["texte"] == ""

    def test_court_peu_sur_non_etiquette_pas_pose(self):
        # 1-2 car. peu sûr, pas une étiquette connue : NON posé, seulement « à relire ».
        m, img = self._une_zone()
        ents, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("Le", 30.0))
        assert ents == []
        assert len(a_relire) == 1
        assert a_relire[0]["texte"] == "Le"

    def test_court_peu_sur_etiquette_connue_pose(self):
        # 1-2 car. peu sûr mais étiquette connue (EP) : posé quand même.
        m, img = self._une_zone()
        ents, _ = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("EP", 30.0))
        assert len(ents) == 1
        assert ents[0].geometry["text"] == "EP"

    def test_court_mais_sur_pose(self):
        # 1-2 car. mais confiance haute : posé (la suppression ne vise que le peu sûr).
        m, img = self._une_zone()
        ents, _ = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("Le", 95.0))
        assert len(ents) == 1

    def test_trois_caracteres_peu_sur_pose(self):
        # ≥ 3 car. peu sûr : toujours posé (la règle ne vise que 1-2 car.).
        m, img = self._une_zone()
        ents, _ = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("abc", 30.0))
        assert len(ents) == 1

    def test_etiquette_ponctuee_reconnue(self):
        from config import Config
        assert ocr_plan._est_etiquette("EP.", Config)
        assert ocr_plan._est_etiquette(" ep ", Config)
        assert not ocr_plan._est_etiquette("Le", Config)

    def test_nombre_trois_chiffres_peu_sur_va_a_relire(self):
        # \d{3} retiré des motifs : un nombre peu sûr est posé mais listé « à relire ».
        m, img = self._une_zone()
        ents, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("805", 30.0))
        assert len(ents) == 1
        assert len(a_relire) == 1
        assert a_relire[0]["texte"] == "805"

    def test_image_de_zone_ecrite_pour_relecture(self, tmp_path):
        m, img = self._une_zone()
        _, a_relire = ocr_plan.entites_texte(
            m, img, DPI, img.shape[0], ocr_fn=lambda c: ("xg", 30.0),
            dossier_relire=tmp_path, nom="planA")
        chemin = a_relire[0]["image"]
        assert chemin is not None
        from pathlib import Path
        assert Path(chemin).exists()
