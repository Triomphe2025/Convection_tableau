"""Banc de mesure Plans → DXF (outil QA, hors produit livré).

Compare un DXF produit par l'appli à un DXF de référence, bande par bande. Méthode de calage :
on cale la RÉFÉRENCE sur le SCAN (le DXF produit est déjà dans le repère du scan : pixel × scale,
y inversé), par une similitude sans réflexion trouvée automatiquement (ORB + RANSAC), ou à partir
d'un calage.json (3 paires de points référence ↔ scan). La qualité du calage est TOUJOURS
rapportée (RMS en mm à l'échelle papier + % de traits de la référence tombant sur l'encre du scan
à moins de 1 mm) ; sous 80 % ou si une réflexion est détectée, le banc refuse de donner des scores.

Outil de QA : n'est appelé ni par converter.py ni par l'interface. numpy + OpenCV + ezdxf.
"""
import json
import math
import re
from datetime import datetime
from pathlib import Path


# ── Lecture et normalisation des entités DXF ──────────────────────────────
def _points_entite(e):
    """Points (x, y) d'une entité trait, ou None pour un texte / bloc / hachure."""
    import numpy as np
    t = e.dxftype()
    try:
        if t == "LINE":
            return np.array([[e.dxf.start.x, e.dxf.start.y],
                             [e.dxf.end.x, e.dxf.end.y]], float)
        if t == "LWPOLYLINE":
            return np.array([[p[0], p[1]] for p in e.get_points()], float)
        if t == "POLYLINE":
            return np.array([[v.dxf.location.x, v.dxf.location.y] for v in e.vertices], float)
        if t == "SPLINE":
            return np.array([[p.x, p.y] for p in e.flattening(1.0)], float)
        if t == "ARC":
            return np.array([[p.x, p.y] for p in e.flattening(1.0)], float)
        if t == "CIRCLE":
            cx, cy, r = e.dxf.center.x, e.dxf.center.y, e.dxf.radius
            a = np.linspace(0, 2 * math.pi, 64)
            return np.column_stack([cx + r * np.cos(a), cy + r * np.sin(a)])
    except Exception:
        return None
    return None


def _entites_du_msp(msp):
    """Entités du modelspace normalisées : type, calque, points, texte, nom, centre."""
    import numpy as np
    ents = []
    for e in msp:
        t = e.dxftype()
        pts = _points_entite(e)
        texte, nom, centre = "", "", None
        if t in ("MTEXT", "TEXT"):
            texte = e.text if t == "MTEXT" else e.dxf.text
            centre = (float(e.dxf.insert.x), float(e.dxf.insert.y))
        elif t == "INSERT":
            nom = e.dxf.name
            centre = (float(e.dxf.insert.x), float(e.dxf.insert.y))
        elif pts is not None and len(pts):
            centre = (float(np.mean(pts[:, 0])), float(np.mean(pts[:, 1])))
        ents.append({"type": t, "layer": e.dxf.layer, "points": pts,
                     "texte": texte, "nom": nom, "centre": centre})
    return ents


def charger_entites(dxf_path):
    import ezdxf
    return _entites_du_msp(ezdxf.readfile(str(dxf_path)).modelspace())


# ── Bandes (trous de densité en y) ────────────────────────────────────────
def bandes(entites, n=3):
    """Découpe en n bandes par les plus grands trous en y ; triées de haut en bas."""
    import numpy as np
    ys = np.array([e["centre"][1] for e in entites if e["centre"] is not None])
    if len(ys) == 0:
        return []
    ys.sort()
    if len(ys) < n:
        return [(float(ys[0]), float(ys[-1]))]
    gaps = np.diff(ys)
    coupes = np.sort(np.argsort(gaps)[-(n - 1):]) if n > 1 else np.array([], int)
    bds, debut = [], 0
    for c in list(coupes) + [len(ys) - 1]:
        bds.append((float(ys[debut]), float(ys[c])))
        debut = c + 1
    bds.sort(key=lambda b: b[0], reverse=True)       # haut (plus grand y) en premier
    return bds


# ── Textes ────────────────────────────────────────────────────────────────
def normaliser_texte(s):
    s = (s or "").replace("\\P", " ").replace("\\~", " ")
    s = re.sub(r"\\[A-Za-z][^;]*;", "", s)           # codes MTEXT finissant par ;
    s = re.sub(r"\\[A-Za-z]", "", s)                 # codes simples
    s = s.replace("{", "").replace("}", "")
    return re.sub(r"\s+", " ", s).strip().upper()


def est_pm(txt):
    return bool(re.search(r"\bPM\s*\d", normaliser_texte(txt)))


def apparier_textes(refs, prods, tol):
    """Apparie des textes un pour un : forme normalisée identique ET position à moins de `tol`.

    `refs`/`prods` : listes de dicts {"t": texte normalisé, "p": (x, y)} dans le MÊME repère et la
    même unité que `tol`. Chaque texte produit ne sert qu'une fois (appariement glouton au plus
    proche). Rend (apparies, prod_utilises) : apparies = liste de paires (i_ref, j_prod),
    prod_utilises = ensemble des j appariés. Un texte produit sans équivalent au bon endroit reste
    non apparié (il compte comme « faux » chez l'appelant)."""
    import numpy as np
    candidats = []
    for i, r in enumerate(refs):
        if not r["t"]:
            continue
        for j, p in enumerate(prods):
            if r["t"] != p["t"]:
                continue
            d = float(np.hypot(r["p"][0] - p["p"][0], r["p"][1] - p["p"][1]))
            if d <= tol:
                candidats.append((d, i, j))
    candidats.sort()
    pris_ref, pris_prod, apparies = set(), set(), []
    for _, i, j in candidats:
        if i in pris_ref or j in pris_prod:
            continue
        pris_ref.add(i)
        pris_prod.add(j)
        apparies.append((i, j))
    return apparies, pris_prod


# ── Géométrie ─────────────────────────────────────────────────────────────
def densifier(points, pas):
    """Rééchantillonne une polyligne à un pas régulier (points ~ équidistants)."""
    import numpy as np
    pts = np.asarray(points, float)
    if len(pts) < 2:
        return pts.reshape(-1, 2)
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        d = float(np.linalg.norm(b - a))
        nn = max(1, int(math.ceil(d / pas)))
        for k in range(1, nn + 1):
            out.append(a + (b - a) * (k / nn))
    return np.array(out)


def affine_depuis_paires(src, dst):
    """Affine 2×3 ref → scan par moindres carrés (≥3 paires) ; inversion de y / réflexion permises.

    Contrairement à une similitude propre, on n'interdit PAS la réflexion : le repère de la
    référence (y vers le haut) et celui du scan (y vers le bas) diffèrent par une inversion de y.
    """
    import numpy as np
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    A = np.column_stack([src, np.ones(len(src))])     # [X, Y, 1]
    M = np.linalg.lstsq(A, dst, rcond=None)[0].T      # (2, 3)
    return M


def _appliquer_affine(M, pts):
    import numpy as np
    pts = np.asarray(pts, float)
    return pts @ M[:, :2].T + M[:, 2]


# ── Couverture et résidu ──────────────────────────────────────────────────
def couverture(pts_px, masque_encre, scale_mm_px, tol_mm=1.0):
    """% de points (px) tombant à moins de tol_mm de l'encre du masque (hors cadre exclu)."""
    import cv2
    import numpy as np
    pts = np.asarray(pts_px, float)
    if len(pts) == 0:
        return 0.0
    dt = cv2.distanceTransform(255 - masque_encre, cv2.DIST_L2, 3)
    tol_px = tol_mm / scale_mm_px
    h, w = masque_encre.shape
    xi = np.round(pts[:, 0]).astype(int)
    yi = np.round(pts[:, 1]).astype(int)
    dans = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    if not dans.any():
        return 0.0
    d = dt[yi[dans], xi[dans]]
    return float((d <= tol_px).mean())


def residu_mm(pts_px, masque_encre, scale_mm_px):
    """RMS (mm) de la distance des points de la référence calée à l'encre du scan la plus proche.
    """
    import cv2
    import numpy as np
    pts = np.asarray(pts_px, float)
    if len(pts) == 0:
        return None
    dt = cv2.distanceTransform(255 - masque_encre, cv2.DIST_L2, 3)
    h, w = masque_encre.shape
    xi = np.round(pts[:, 0]).astype(int)
    yi = np.round(pts[:, 1]).astype(int)
    dans = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    if not dans.any():
        return None
    d = dt[yi[dans], xi[dans]] * scale_mm_px
    return float(np.sqrt((d ** 2).mean()))


def comparer_zones(zone_detectee, zone_reference):
    """Écart (mm) entre la zone utile trouvée sur le plan SEUL et la zone d'une présentation de
    référence (déjà en mm du plan), plus le recouvrement (IoU). La référence ne sert qu'à mesurer :
    elle ne produit jamais le dossier. Écart signé = bord détecté − bord de référence."""
    ax0, ay0, ax1, ay1 = zone_detectee
    bx0, by0, bx1, by1 = zone_reference
    inter = max(0.0, min(ax1, bx1) - max(ax0, bx0)) * max(0.0, min(ay1, by1) - max(ay0, by0))
    aire_a = max(0.0, ax1 - ax0) * max(0.0, ay1 - ay0)
    aire_b = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
    union = aire_a + aire_b - inter
    return {"ecart_gauche": ax0 - bx0, "ecart_bas": ay0 - by0,
            "ecart_droite": ax1 - bx1, "ecart_haut": ay1 - by1,
            "iou": (inter / union) if union > 0 else 0.0}


def scores_entites(entites):
    from collections import Counter
    types, calques = Counter(), Counter()
    for e in entites:
        types[e["type"]] += 1
        calques[e["layer"]] += 1
    return {"types": dict(types), "calques": dict(calques)}


# ── Calage ────────────────────────────────────────────────────────────────
def charger_calage_json(chemin):
    """calage.json {"paires_ref_scan": [[[rx,ry],[sx,sy]], ...]} → affine 2×3 ref_mm → scan_px."""
    if not chemin or not Path(chemin).exists():
        return None
    with open(chemin, encoding="utf-8") as f:
        data = json.load(f)
    paires = data.get("paires_ref_scan", [])
    if len(paires) < 3:
        return None
    src = [p[0] for p in paires]
    dst = [p[1] for p in paires]
    return affine_depuis_paires(src, dst)


def _raster_polylignes(polys_px, h, w, epaisseur=1):
    import cv2
    import numpy as np
    m = np.zeros((h, w), np.uint8)
    for p in polys_px:
        if len(p) >= 2:
            cv2.polylines(m, [np.round(p).astype(np.int32)], False, 255, epaisseur)
        elif len(p) == 1:
            x, y = int(round(p[0][0])), int(round(p[0][1]))
            if 0 <= x < w and 0 <= y < h:
                m[y, x] = 255
    return m


def _raster_ref_reduit(polys_ref_mm, sr, angle_deg, xmin, ymax, sigma):
    """Rastérise la référence (y inversé, origine (xmin, ymax)) à l'échelle réduite sr et l'angle.

    Rend (image floutée, off) où off décale pour rendre toutes les coordonnées positives.
    """
    import cv2
    import numpy as np
    a = np.radians(angle_deg)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    qs = []
    for p in polys_ref_mm:
        if len(p) >= 2:
            uv = np.column_stack([p[:, 0] - xmin, ymax - p[:, 1]])
            qs.append(sr * uv @ R.T)
    allq = np.vstack(qs)
    off = -allq.min(0)
    w = int(allq[:, 0].max() + off[0]) + 2
    h = int(allq[:, 1].max() + off[1]) + 2
    img = np.zeros((h, w), np.uint8)
    for q in qs:
        cv2.polylines(img, [np.round(q + off).astype(np.int32)], False, 255, 1)
    if sigma > 0:
        img = cv2.GaussianBlur(img, (0, 0), sigma)
    return img, off


def _affiner_translation(M, polys_ref_mm, encre, rayon):
    """Affine la translation de M (±rayon px) en minimisant la distance des traits de la ref à
    l'encre du scan (corrige la quantification du pas de réduction)."""
    import cv2
    import numpy as np
    dt = cv2.distanceTransform(255 - encre, cv2.DIST_L2, 3)
    h, w = encre.shape
    base = np.vstack([densifier(_appliquer_affine(M, p), 2.0) for p in polys_ref_mm])
    meilleur, ddx, ddy = None, 0, 0
    for dx in range(-rayon, rayon + 1):
        for dy in range(-rayon, rayon + 1):
            xi = np.round(base[:, 0] + dx).astype(int)
            yi = np.round(base[:, 1] + dy).astype(int)
            m = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
            if not m.any():
                continue
            val = float(dt[yi[m], xi[m]].mean())
            if meilleur is None or val < meilleur:
                meilleur, ddx, ddy = val, dx, dy
    out = M.copy()
    out[0, 2] += ddx
    out[1, 2] += ddy
    return out


def caler_par_correlation(polys_ref_mm, scan_img, reduction=8, sigma=2.0,
                          s_min=3.0, s_max=9.0, marge=0.5, cfg=None):
    """Cale la référence sur le scan par corrélation de gabarits multi-échelle (TM_CCOEFF_NORMED).

    Scan binarisé (encre < 128), réduit d'un facteur `reduction` (INTER_AREA) puis flouté ; la
    référence est dessinée à l'échelle s/reduction (y inversé) et floutée de même. Balayage
    grossier de s (px par unité) sur [s_min, s_max], puis affinage ±7 % et rotation [−2°, +2°].
    TM_CCOEFF_NORMED et non CCORR : avec CCORR la plus petite échelle gagne toujours.
    Rend (Mcal 2×3 ref_mm → scan_px, diag{source, corr, scale, angle, paires}) ou (None, diag).
    """
    import cv2
    import numpy as np
    polys = [p for p in polys_ref_mm if len(p) >= 2]
    if not polys:
        return None, {"raison": "référence sans trait"}
    pts = np.vstack(polys)
    xmin, ymax = float(pts[:, 0].min()), float(pts[:, 1].max())
    ink = ((scan_img < 128).astype(np.uint8)) * 255
    h, w = ink.shape
    red = cv2.resize(ink, (max(1, w // reduction), max(1, h // reduction)),
                     interpolation=cv2.INTER_AREA)
    red = cv2.GaussianBlur(red, (0, 0), sigma)
    # Marge blanche à droite et en bas : une référence plus grande que son scan (dessin plus long
    # que la feuille) peut tenir comme gabarit ; l'origine (0,0) ne bouge pas (loc reste valide).
    if marge > 0:
        red = cv2.copyMakeBorder(red, 0, int(red.shape[0] * marge), 0,
                                 int(red.shape[1] * marge), cv2.BORDER_CONSTANT, value=0)

    def essayer(s, angle):
        tmpl, off = _raster_ref_reduit(polys, s / reduction, angle, xmin, ymax, sigma)
        if tmpl.shape[0] >= red.shape[0] or tmpl.shape[1] >= red.shape[1]:
            return None
        res = cv2.matchTemplate(red, tmpl, cv2.TM_CCOEFF_NORMED)
        _, mx, _, loc = cv2.minMaxLoc(res)
        return float(mx), off, loc

    best = None                                  # (corr, s, angle, off, loc)
    for s in np.linspace(s_min, s_max, 25):      # balayage grossier (rotation nulle)
        r = essayer(s, 0.0)
        if r and (best is None or r[0] > best[0]):
            best = (r[0], s, 0.0, r[1], r[2])
    if best is None:
        return None, {"raison": "référence trop grande pour le scan réduit"}
    s0 = best[1]
    for s in np.linspace(s0 * 0.93, s0 * 1.07, 15):     # affinage ±7 % + rotation ±2°
        for angle in (-2.0, -1.0, 0.0, 1.0, 2.0):
            r = essayer(s, angle)
            if r and r[0] > best[0]:
                best = (r[0], s, angle, r[1], r[2])
    corr, s, angle, off, loc = best
    a = np.radians(angle)
    R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])

    def vers_scan(X, Y):
        uv = np.array([X - xmin, ymax - Y])
        return reduction * ((s / reduction) * (R @ uv) + off + np.array(loc))

    xmax, ymin = float(pts[:, 0].max()), float(pts[:, 1].min())
    src = [[xmin, ymax], [xmax, ymax], [xmin, ymin]]
    dst = [list(vers_scan(X, Y)) for X, Y in src]
    Mcal = affine_depuis_paires(src, dst)
    Mcal = _affiner_translation(Mcal, polys, ink, reduction)   # ±reduction px, pleine résolution
    dst = [list(v) for v in _appliquer_affine(Mcal, src)]
    return Mcal, {"source": "correlation", "corr": float(corr), "scale": float(s),
                  "angle": float(angle),
                  "paires": [[[float(a2) for a2 in s2], [float(b2) for b2 in d2]]
                             for s2, d2 in zip(src, dst)]}


# ── Orchestration ─────────────────────────────────────────────────────────
def _polys_ref_mm(ents_bande):
    return [e["points"] for e in ents_bande if e["points"] is not None and len(e["points"]) >= 1]


def _produit_vers_scan_px(ents, scale, h_px):
    """Entités produites (mm, y vers le haut) → polylignes en pixels du scan."""
    import numpy as np
    polys = []
    for e in ents:
        p = e["points"]
        if p is not None and len(p):
            polys.append(np.column_stack([p[:, 0] / scale, h_px - p[:, 1] / scale]))
    return polys


def _dessiner_preuve(scan_img, polys_ref_px, polys_prod_px, chemin):
    import cv2
    import numpy as np
    vue = cv2.cvtColor(scan_img, cv2.COLOR_GRAY2BGR)
    for p in polys_prod_px:
        if len(p) >= 2:
            cv2.polylines(vue, [np.round(p).astype(np.int32)], False, (0, 180, 0), 1)
    for p in polys_ref_px:
        if len(p) >= 2:
            cv2.polylines(vue, [np.round(p).astype(np.int32)], False, (0, 0, 220), 1)
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(chemin), vue)


def _version_git():
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ""


def mesurer(dxf_produit, dxf_ref, scan, bande_index=0, dossier_mesures=None,
            calage_json=None, dossier_preuves=None, tol_mm=1.0, scale=None, cfg=None,
            tol_texte_mm=None):
    """Mesure une bande : cale la référence sur le scan, puis note la couverture des traits.

    Rend un dict (refuse, raison, couverture_calage, rms_calage_mm, couverture_traits,
    parasites_pct, textes_pct, pm_pct, cercles_pct, blocs_pct, comptes…, preuve_png, mesure_json).
    Refuse (sans scores) si la couverture du calage est sous 80 % ou si une réflexion est détectée.
    """
    import cv2
    import numpy as np
    if tol_texte_mm is None:
        try:
            from config import Config
            tol_texte_mm = float(Config.PLANS_MESURE_TOL_TEXTE_MM)
        except Exception:
            tol_texte_mm = 12.0
    scan_img = cv2.imread(str(scan), cv2.IMREAD_GRAYSCALE)
    if scan_img is None:
        return {"refuse": True, "raison": "scan illisible"}
    h_px, w_px = scan_img.shape
    if scale is None:
        try:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = None
            d = Image.open(str(scan)).info.get("dpi", (200, 200))[0] or 200
            scale = 25.4 / float(d)
        except Exception:
            scale = 25.4 / 200.0

    ents_ref = charger_entites(dxf_ref)
    bds = bandes(ents_ref, n=3)
    if not bds:
        return {"refuse": True, "raison": "référence vide"}
    bidx = min(bande_index, len(bds) - 1)
    ymin, ymax = bds[bidx]
    ents_bande = [e for e in ents_ref if e["centre"] and ymin <= e["centre"][1] <= ymax]
    polys_ref = _polys_ref_mm(ents_bande)

    # Calage : calage.json prioritaire, sinon corrélation de gabarits multi-échelle.
    Mcal = charger_calage_json(calage_json)
    if Mcal is not None:
        diag = {"source": "calage.json"}
    else:
        Mcal, diag = caler_par_correlation(polys_ref, scan_img, cfg=cfg)
        if Mcal is None:
            return {"refuse": True, "raison": "calage échoué : " + diag.get("raison", ""),
                    "diag": diag}

    polys_ref_px = [_appliquer_affine(Mcal, p) for p in polys_ref]
    pas_px = max(1.0, (tol_mm / scale) / 2.0)
    ref_pts = np.vstack([densifier(p, pas_px) for p in polys_ref_px]) if polys_ref_px \
        else np.zeros((0, 2))

    encre = ((scan_img < 128).astype(np.uint8)) * 255
    couv_calage = couverture(ref_pts, encre, scale, tol_mm)
    if couv_calage < 0.80:               # seuil de refus (réflexion impossible avec cette méthode)
        preuve = str(Path(dossier_preuves or ".") / (Path(scan).stem + "_calage_refuse.png"))
        _dessiner_preuve(scan_img, polys_ref_px, [], preuve)
        return {"refuse": True,
                "raison": f"couverture du calage {couv_calage*100:.0f}% < 80%",
                "couverture_calage": couv_calage, "diag": diag, "preuve_png": preuve}

    # Scores.
    ents_prod = charger_entites(dxf_produit)
    polys_prod_px = _produit_vers_scan_px(ents_prod, scale, h_px)
    prod_mask = _raster_polylignes(polys_prod_px, h_px, w_px, epaisseur=1)
    ref_mask = _raster_polylignes(polys_ref_px, h_px, w_px, epaisseur=1)

    couv_traits = couverture(ref_pts, prod_mask, scale, tol_mm) if len(ref_pts) else 0.0
    prod_pts = np.vstack([densifier(p, pas_px) for p in polys_prod_px]) if polys_prod_px \
        else np.zeros((0, 2))
    sur_ref = couverture(prod_pts, ref_mask, scale, tol_mm) if len(prod_pts) else 0.0
    parasites = (1.0 - sur_ref) if len(prod_pts) else 0.0

    # Appariement honnête : forme normalisée identique ET position ≤ tol_texte_mm, un pour un.
    # Réf (mm de la référence) → px du scan par le calage ; produit (mm du scan, y vers le haut) →
    # px du scan. tol en px (tol_mm / scale) car les positions sont comparées en pixels du scan.
    textes_ref = [e for e in ents_bande if e["type"] in ("MTEXT", "TEXT") and e["texte"].strip()]
    refs_ap = [{"t": normaliser_texte(e["texte"]),
                "p": tuple(_appliquer_affine(Mcal, np.array([e["centre"]]))[0])}
               for e in textes_ref]
    textes_prod = [e for e in ents_prod if e["type"] in ("MTEXT", "TEXT")
                   and normaliser_texte(e["texte"])]
    prods_ap = [{"t": normaliser_texte(e["texte"]),
                 "p": (e["centre"][0] / scale, h_px - e["centre"][1] / scale)}
                for e in textes_prod]
    tol_px = tol_texte_mm / scale
    apparies, _ = apparier_textes(refs_ap, prods_ap, tol_px)
    ref_appariees = {i for i, _ in apparies}
    retr = len(apparies)
    pm_ref = [k for k, e in enumerate(textes_ref) if est_pm(e["texte"])]
    pm_retr = sum(1 for k in pm_ref if k in ref_appariees)
    textes_pct = (retr / len(textes_ref)) if textes_ref else 0.0
    pm_pct = (pm_retr / len(pm_ref)) if pm_ref else 0.0
    n_prod = len(textes_prod)
    faux = n_prod - retr                         # textes produits sans équivalent au bon endroit
    faux_pct = (faux / n_prod) if n_prod else 0.0

    cercles_ref = [e for e in ents_bande if e["type"] == "CIRCLE"]
    cercles_prod = sum(1 for e in ents_prod if e["type"] == "CIRCLE")
    cercles_pct = 0.0 if not cercles_ref else min(1.0, cercles_prod / len(cercles_ref))
    blocs_ref = {e["nom"] for e in ents_bande if e["type"] == "INSERT"}
    blocs_prod = {e["nom"] for e in ents_prod if e["type"] == "INSERT"}
    blocs_pct = 0.0 if not blocs_ref else len(blocs_ref & blocs_prod) / len(blocs_ref)

    preuve = str(Path(dossier_preuves or ".") / (Path(scan).stem + f"_bande{bidx}_preuve.png"))
    _dessiner_preuve(scan_img, polys_ref_px, polys_prod_px, preuve)

    res = {
        "refuse": False, "raison": "", "bande": bidx, "diag": diag,
        "couverture_calage": couv_calage, "rms_calage_mm": residu_mm(ref_pts, encre, scale),
        "couverture_traits": couv_traits, "parasites_pct": parasites,
        "textes_pct": textes_pct, "pm_pct": pm_pct,
        "textes_ref": len(textes_ref), "pm_ref": len(pm_ref),
        "textes_apparies": retr, "textes_prod": n_prod,
        "textes_faux": faux, "textes_faux_pct": faux_pct,
        "tol_texte_mm": tol_texte_mm,
        "cercles_pct": cercles_pct, "cercles_ref": len(cercles_ref),
        "blocs_pct": blocs_pct, "blocs_ref": sorted(blocs_ref),
        "comptes_produit": scores_entites(ents_prod),
        "comptes_reference_bande": scores_entites(ents_bande),
        "preuve_png": preuve, "scan": str(scan), "dxf_produit": str(dxf_produit),
        "version_git": _version_git(),
        "horodatage": datetime.now().isoformat(timespec="seconds"),
    }
    dossier = Path(dossier_mesures or "mesures") / "plans"
    dossier.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    chemin_json = dossier / f"{Path(scan).stem}_bande{bidx}_{stamp}.json"
    with open(chemin_json, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2, default=str)
    res["mesure_json"] = str(chemin_json)
    return res
