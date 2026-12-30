"""Équivalence des versions rapides de cad/ocr_plan.py (étape 3-bis — vitesse).

Les fonctions `_tirets_axe`, `regrouper_zones`, `_rogner_redresse` sont refondues pour travailler
sur la boîte de chaque composant (et non toute l'image à chaque étiquette) : la SORTIE doit rester
strictement identique. Ce module fige une copie de l'ancienne logique (``*_ref``, lente mais sûre)
et vérifie, sur des masques et images fabriqués, que la version de production donne exactement les
mêmes zones, le même masque de tirets et les mêmes rognages redressés (pixel pour pixel).
"""
import math

import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from cad import ocr_plan  # noqa: E402
from config import Config  # noqa: E402

DPI = 200.0


# ── Références figées : copie EXACTE de l'ancienne logique (np.where sur toute l'image) ──────────
def _tirets_axe_ref(m, dpi, cfg):
    ep_max = cfg.PLANS_OCR_TIRET_EPAISSEUR_MAX_MM * dpi / 25.4
    lo_min = cfg.PLANS_OCR_TIRET_LONGUEUR_MIN_MM * dpi / 25.4
    ratio_min = cfg.PLANS_OCR_TIRET_RATIO_MIN
    nb, labels = cv2.connectedComponents(m, connectivity=8)
    cands = []
    for lab in range(1, nb):
        ys, xs = np.where(labels == lab)
        if len(xs) < 3:
            continue
        pts = np.column_stack([xs, ys]).astype(np.int32)
        cx, cy, longueur, ep, angle = ocr_plan._rect_lecture(cv2.minAreaRect(pts))
        if ep <= ep_max and longueur >= lo_min and longueur >= ratio_min * max(ep, 1e-6):
            cands.append((lab, cx, cy, angle))
    tirets = np.zeros_like(m)
    tol_ang = cfg.PLANS_OCR_TIRET_ANGLE_TOL_DEG
    tol_perp = cfg.PLANS_OCR_TIRET_COLIN_MM * dpi / 25.4
    confirmes = set()
    for i in range(len(cands)):
        _, cxi, cyi, ai = cands[i]
        a = math.radians(ai)
        for j in range(i + 1, len(cands)):
            _, cxj, cyj, aj = cands[j]
            da = abs(ai - aj)
            da = min(da, 180.0 - da)
            if da > tol_ang:
                continue
            perp = abs(-(cxj - cxi) * math.sin(a) + (cyj - cyi) * math.cos(a))
            if perp <= tol_perp:
                confirmes.add(cands[i][0])
                confirmes.add(cands[j][0])
    for lab in confirmes:
        tirets[labels == lab] = 1
    return tirets


def _regrouper_zones_ref(text_mask, dpi, cfg=None):
    cfg = cfg or Config
    m = (np.asarray(text_mask) > 0).astype(np.uint8)
    if m.ndim != 2 or m.sum() == 0:
        return []
    if getattr(cfg, "PLANS_OCR_TIRETS_ECARTES", False):
        tirets = _tirets_axe_ref(m, dpi, cfg)
        m = np.where(tirets > 0, 0, m).astype(np.uint8)
        if m.sum() == 0:
            return []
    dilate_px = max(1, int(round(cfg.PLANS_OCR_DILATE_MM * dpi / 25.4)))
    noyau = cv2.getStructuringElement(cv2.MORPH_RECT, (dilate_px, dilate_px))
    fusion = cv2.dilate(m, noyau, iterations=1)
    nb, labels = cv2.connectedComponents(fusion, connectivity=8)
    h_min = cfg.PLANS_OCR_HAUTEUR_MIN_MM * dpi / 25.4
    h_max = cfg.PLANS_OCR_HAUTEUR_MAX_MM * dpi / 25.4
    zones = []
    for lab in range(1, nb):
        ys, xs = np.where((labels == lab) & (m > 0))
        if len(xs) < 3:
            continue
        pts = np.column_stack([xs, ys]).astype(np.int32)
        cx, cy, longueur, hauteur, angle = ocr_plan._rect_lecture(cv2.minAreaRect(pts))
        if hauteur < h_min or hauteur > h_max:
            continue
        x0, y0, w0, h0 = int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), \
            int(ys.max() - ys.min() + 1)
        zones.append({"rect": (cx, cy, longueur, hauteur, angle),
                      "box": (x0, y0, w0, h0), "aire": int(len(xs))})
    return zones


def _rogner_redresse_ref(image_grise, zone, cfg):
    cx, cy, longueur, hauteur, angle = zone["rect"]
    marge = cfg.PLANS_OCR_MARGE_PX
    img = np.asarray(image_grise)
    h_img, w_img = img.shape[:2]
    M = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
    redresse = cv2.warpAffine(img, M, (w_img, h_img), flags=cv2.INTER_CUBIC, borderValue=255)
    lw = int(round(longueur / 2.0)) + marge
    lh = int(round(hauteur / 2.0)) + marge
    x1, x2 = max(0, int(cx) - lw), min(w_img, int(cx) + lw)
    y1, y2 = max(0, int(cy) - lh), min(h_img, int(cy) + lh)
    if x2 <= x1 or y2 <= y1:
        return None
    return redresse[y1:y2, x1:x2]


# ── Fixtures : masques et image, composants variés (lettres, tirets alignés, bord, diagonale) ──
def _masque_riche():
    m = np.zeros((300, 500), dtype=np.uint8)
    # mot horizontal (lettres compactes)
    for k in range(5):
        x = 60 + k * 11
        m[80:92, x:x + 6] = 255
    # mot vertical
    for k in range(4):
        y = 150 + k * 11
        m[y:y + 6, 200:212] = 255
    # deux tirets horizontaux alignés (fins, longs, colinéaires) → à retirer
    m[40:42, 300:340] = 255
    m[40:42, 350:390] = 255
    # un tiret isolé (aucun aligné) → gardé
    m[250:252, 60:100] = 255
    # composant diagonal
    for t in range(40):
        m[120 + t, 400 + t:402 + t] = 255
    # composant touchant le bord gauche
    m[200:212, 0:8] = 255
    # composant touchant le bord droit
    m[260:272, 492:500] = 255
    return m


def _image_grise_gradient(h=300, w=500):
    """Image grise à dégradé 2D + marques sombres (l'interpolation cubique est bien exercée)."""
    xs = np.linspace(0, 255, w, dtype=np.float32)
    ys = np.linspace(0, 255, h, dtype=np.float32)
    img = (xs[None, :] * 0.5 + ys[:, None] * 0.5).astype(np.uint8)
    img[80:92, 60:120] = 15
    img[150:195, 200:212] = 30
    for t in range(40):
        img[120 + t, 400 + t:404 + t] = 5
    return img


def _image_grise_bruit_grande(h=3000, w=4000):
    """Grande image à bruit haute fréquence : aux coordonnées réelles d'un plan (milliers de px),
    une matrice de warp même peu translatée donne des rognages différents (écarts ULP amplifiés par
    le cubique). C'est le régime du vrai scan ; une petite image ne révèle pas l'écart."""
    rng = np.random.default_rng(12345)
    return rng.integers(0, 256, size=(h, w), dtype=np.uint8)


# Zones à grandes coordonnées (cx, cy en milliers de px) + rotation : là où l'écart se manifeste.
_ZONES_GRANDES = [
    {"rect": (3500.0, 2500.0, 300.0, 33.0, 5.0)},
    {"rect": (3700.0, 2600.0, 80.0, 27.0, -8.0)},
    {"rect": (2000.0, 1500.0, 150.0, 30.0, 12.0)},
    {"rect": (3900.0, 2900.0, 90.0, 32.0, 3.0)},
]


class TestTiretsAxeEquivalent:

    def test_meme_masque_de_tirets(self):
        m = (_masque_riche() > 0).astype(np.uint8)
        a = ocr_plan._tirets_axe(m, DPI, Config)
        b = _tirets_axe_ref(m, DPI, Config)
        assert np.array_equal(a, b)

    def test_des_tirets_sont_bien_retires(self):
        m = (_masque_riche() > 0).astype(np.uint8)
        a = ocr_plan._tirets_axe(m, DPI, Config)
        assert a.sum() > 0           # les deux tirets alignés doivent être marqués


class TestRegrouperZonesEquivalent:

    def _memes_zones(self, zones_a, zones_b):
        assert len(zones_a) == len(zones_b)
        for za, zb in zip(zones_a, zones_b):
            assert za["box"] == zb["box"]
            assert za["aire"] == zb["aire"]
            assert za["rect"] == pytest.approx(zb["rect"], abs=0.0, rel=0.0)

    def test_memes_zones_masque_riche(self):
        m = _masque_riche()
        self._memes_zones(ocr_plan.regrouper_zones(m, DPI, Config),
                          _regrouper_zones_ref(m, DPI, Config))

    def test_memes_zones_mot_simple(self):
        m = np.zeros((200, 200), dtype=np.uint8)
        for k in range(4):
            m[90:102, 40 + k * 10:46 + k * 10] = 255
        self._memes_zones(ocr_plan.regrouper_zones(m, DPI, Config),
                          _regrouper_zones_ref(m, DPI, Config))


class TestRognerRedresseEquivalent:

    def _memes_crops(self, img):
        m = _masque_riche()
        zones = ocr_plan.regrouper_zones(m, DPI, Config)
        assert zones                      # il y a bien des zones à rogner
        for zone in zones:
            a = ocr_plan._rogner_redresse(img, zone, Config)
            b = _rogner_redresse_ref(img, zone, Config)
            if a is None or b is None:
                assert a is b
                continue
            assert a.shape == b.shape
            assert np.array_equal(a, b)

    def test_memes_crops_image_gradient(self):
        self._memes_crops(_image_grise_gradient())

    def test_memes_crops_grandes_coordonnees_bruit(self):
        # Aux coordonnées réelles d'un plan, le bruit révèle tout écart d'arithmétique du warp :
        # une matrice translatée (optimisation naïve) donnerait des pixels différents ici.
        img = _image_grise_bruit_grande()
        for zone in _ZONES_GRANDES:
            a = ocr_plan._rogner_redresse(img, zone, Config)
            b = _rogner_redresse_ref(img, zone, Config)
            assert a is not None and b is not None
            assert a.shape == b.shape
            assert np.array_equal(a, b)
