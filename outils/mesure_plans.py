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


def similitude_depuis_paires(src, dst):
    """Similitude (échelle, rotation propre, translation) par Umeyama — jamais de réflexion."""
    import numpy as np
    src = np.asarray(src, float)
    dst = np.asarray(dst, float)
    mu_s, mu_d = src.mean(0), dst.mean(0)
    s0, d0 = src - mu_s, dst - mu_d
    cov = (d0.T @ s0) / len(src)
    U, D, Vt = np.linalg.svd(cov)
    S = np.eye(2)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:     # force une rotation propre
        S[1, 1] = -1
    R = U @ S @ Vt
    var_s = (s0 ** 2).sum() / len(src)
    scale = float((D * np.diag(S)).sum() / var_s) if var_s > 0 else 1.0
    t = mu_d - scale * (R @ mu_s)
    return {"s": scale, "R": R, "t": t}


def appliquer_similitude(sim, pts):
    import numpy as np
    pts = np.asarray(pts, float)
    return (sim["s"] * pts @ sim["R"].T) + sim["t"]


def _matrice_2x3(sim):
    import numpy as np
    M = np.zeros((2, 3))
    M[:, :2] = sim["s"] * sim["R"]
    M[:, 2] = sim["t"]
    return M


def _appliquer_affine(M, pts):
    import numpy as np
    pts = np.asarray(pts, float)
    return pts @ M[:, :2].T + M[:, 2]


def est_reflexion(mat2x2):
    import numpy as np
    return bool(np.linalg.det(np.asarray(mat2x2, float)) < 0)


def etendue_relative(polys_px, h, w):
    """Plus grand côté de la boîte englobante de la référence calée ÷ plus grand côté du scan.

    Proche de 0 = calage dégénéré (la référence s'effondre) ; ~1 = elle remplit le scan.
    """
    import numpy as np
    pts = np.vstack([p for p in polys_px if len(p)]) if polys_px else np.zeros((0, 2))
    if len(pts) == 0:
        return 0.0
    cote = max(pts[:, 0].max() - pts[:, 0].min(), pts[:, 1].max() - pts[:, 1].min())
    return float(cote / max(h, w))


def verdict_calage_auto(diag, etendue_rel, min_etendue=0.25, min_inliers=15):
    """Un calage automatique est-il digne de confiance ? → (ok, raison). Refuse si réflexion,
    trop peu d'appariements, ambiguïté de symétrie verticale (flip ≥ normal) ou étendue effondrée.
    """
    if diag.get("reflexion"):
        return False, "réflexion détectée (dessin peut-être retourné)"
    n = diag.get("inliers", 0)
    nf = diag.get("inliers_flip", 0)
    if n < min_inliers:
        return False, f"trop peu d'appariements fiables ({n})"
    if nf >= n:
        return False, f"calage ambigu : le scan retourné s'apparie autant ({nf} vs {n})"
    if etendue_rel < min_etendue:
        return False, f"calage invraisemblable (référence sur {etendue_rel*100:.0f}% du cadre)"
    return True, ""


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


def rms_mm(src, dst, sim, scale_mm_px):
    import numpy as np
    proj = appliquer_similitude(sim, src)
    res = np.linalg.norm(proj - np.asarray(dst, float), axis=1)
    return float(np.sqrt((res ** 2).mean())) * scale_mm_px


def scores_entites(entites):
    from collections import Counter
    types, calques = Counter(), Counter()
    for e in entites:
        types[e["type"]] += 1
        calques[e["layer"]] += 1
    return {"types": dict(types), "calques": dict(calques)}


# ── Calage ────────────────────────────────────────────────────────────────
def charger_calage_json(chemin):
    """calage.json {"paires_ref_scan": [[[rx,ry],[sx,sy]], ...]} → similitude ref_mm → scan_px."""
    if not chemin or not Path(chemin).exists():
        return None
    with open(chemin, encoding="utf-8") as f:
        data = json.load(f)
    paires = data.get("paires_ref_scan", [])
    if len(paires) < 2:
        return None
    src = [p[0] for p in paires]
    dst = [p[1] for p in paires]
    return similitude_depuis_paires(src, dst)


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


def _calage_auto(polys_ref_mm, scan_img, scale_mm_px):
    """Cale la référence (polylignes mm) sur le scan par ORB + RANSAC (similitude, sans réflexion).

    Rend (M 2x3 ref_mm → scan_px, diag) ou (None, diag) si l'appariement échoue. Détecte une
    réflexion en comparant l'appariement au scan et au scan retourné verticalement.
    """
    import cv2
    import numpy as np
    h, w = scan_img.shape
    pts = np.vstack([p for p in polys_ref_mm if len(p)]) if polys_ref_mm else np.zeros((0, 2))
    if len(pts) < 4:
        return None, {"raison": "référence sans trait"}
    # Rastériser la référence à une taille comparable au scan (ratio d'échelle ~ 1 pour ORB).
    xmin, ymin = pts.min(0)
    xmax, ymax = pts.max(0)
    etendue = max(xmax - xmin, ymax - ymin) or 1.0
    k = (0.9 * max(h, w)) / etendue
    rw = max(1, int((xmax - xmin) * k) + 20)
    rh = max(1, int((ymax - ymin) * k) + 20)
    # T : ref_mm → ref_px (y vers le bas, comme une image).
    polys_refpx = [np.column_stack([(p[:, 0] - xmin) * k + 10,
                                    (ymax - p[:, 1]) * k + 10]) for p in polys_ref_mm if len(p)]
    ref_img = _raster_polylignes(polys_refpx, rh, rw, epaisseur=2)
    orb = cv2.ORB_create(5000)
    k1, d1 = orb.detectAndCompute(ref_img, None)
    k2, d2 = orb.detectAndCompute(255 - scan_img, None)      # encre = premier plan
    if d1 is None or d2 is None or len(k1) < 8 or len(k2) < 8:
        return None, {"raison": "trop peu de points caractéristiques"}
    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    paires = bf.knnMatch(d1, d2, k=2)
    bons = [m for m, n in (p for p in paires if len(p) == 2) if m.distance < 0.75 * n.distance]
    if len(bons) < 6:
        return None, {"raison": f"{len(bons)} appariements seulement"}
    src = np.array([k1[m.queryIdx].pt for m in bons])
    dst = np.array([k2[m.trainIdx].pt for m in bons])
    M, inliers = cv2.estimateAffinePartial2D(src, dst, method=cv2.RANSAC,
                                             ransacReprojThreshold=5.0)
    if M is None:
        return None, {"raison": "RANSAC sans solution"}
    n_in = int(inliers.sum()) if inliers is not None else 0
    # Réflexion : le scan retourné verticalement s'apparie-t-il nettement mieux ?
    k2f, d2f = orb.detectAndCompute(255 - cv2.flip(scan_img, 0), None)
    n_flip = 0
    if d2f is not None and len(k2f) >= 8:
        pf = bf.knnMatch(d1, d2f, k=2)
        bf2 = [m for m, nn in (p for p in pf if len(p) == 2) if m.distance < 0.75 * nn.distance]
        if len(bf2) >= 6:
            _, inf = cv2.estimateAffinePartial2D(
                np.array([k1[m.queryIdx].pt for m in bf2]),
                np.array([k2f[m.trainIdx].pt for m in bf2]),
                method=cv2.RANSAC, ransacReprojThreshold=5.0)
            n_flip = int(inf.sum()) if inf is not None else 0
    reflexion = n_flip > n_in * 1.5
    # Composition M (ref_px → scan_px) ∘ T (ref_mm → ref_px).
    T = np.array([[k, 0, -xmin * k + 10], [0, -k, ymax * k + 10]])
    Mcal = np.array([[M[0, 0], M[0, 1], M[0, 2]], [M[1, 0], M[1, 1], M[1, 2]]]) @ \
        np.vstack([T, [0, 0, 1]])
    return Mcal, {"inliers": n_in, "inliers_flip": n_flip, "reflexion": reflexion}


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
            calage_json=None, dossier_preuves=None, tol_mm=1.0, scale=None, cfg=None):
    """Mesure une bande : cale la référence sur le scan, puis note la couverture des traits.

    Rend un dict (refuse, raison, couverture_calage, rms_calage_mm, couverture_traits,
    parasites_pct, textes_pct, pm_pct, cercles_pct, blocs_pct, comptes…, preuve_png, mesure_json).
    Refuse (sans scores) si la couverture du calage est sous 80 % ou si une réflexion est détectée.
    """
    import cv2
    import numpy as np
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

    # Calage : calage.json prioritaire, sinon automatique.
    diag = {}
    sim = charger_calage_json(calage_json)
    if sim is not None:
        Mcal = _matrice_2x3(sim)
        diag = {"source": "calage.json", "reflexion": est_reflexion(Mcal[:, :2])}
    else:
        Mcal, diag = _calage_auto(polys_ref, scan_img, scale)
        diag["source"] = "auto"
        if Mcal is None:
            return {"refuse": True, "raison": "calage auto échoué : " + diag.get("raison", ""),
                    "diag": diag}
        polys_tmp = [_appliquer_affine(Mcal, p) for p in polys_ref]
        ok, raison = verdict_calage_auto(diag, etendue_relative(polys_tmp, h_px, w_px))
        if not ok:
            preuve = str(Path(dossier_preuves or ".") / (Path(scan).stem + "_calage_refuse.png"))
            _dessiner_preuve(scan_img, polys_tmp, [], preuve)
            return {"refuse": True, "raison": "calage auto non fiable : " + raison,
                    "diag": diag, "preuve_png": preuve}

    polys_ref_px = [_appliquer_affine(Mcal, p) for p in polys_ref]
    pas_px = max(1.0, (tol_mm / scale) / 2.0)
    ref_pts = np.vstack([densifier(p, pas_px) for p in polys_ref_px]) if polys_ref_px \
        else np.zeros((0, 2))

    encre = ((scan_img < 128).astype(np.uint8)) * 255
    couv_calage = couverture(ref_pts, encre, scale, tol_mm)
    if diag.get("reflexion") or couv_calage < 0.80:
        preuve = str(Path(dossier_preuves or ".") / (Path(scan).stem + "_calage_refuse.png"))
        _dessiner_preuve(scan_img, polys_ref_px, [], preuve)
        raison = "réflexion détectée" if diag.get("reflexion") else \
            f"couverture du calage {couv_calage*100:.0f}% < 80%"
        return {"refuse": True, "raison": raison, "couverture_calage": couv_calage,
                "diag": diag, "preuve_png": preuve}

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

    textes_ref = [e for e in ents_bande if e["type"] in ("MTEXT", "TEXT") and e["texte"].strip()]
    textes_prod = {normaliser_texte(e["texte"]) for e in ents_prod
                   if e["type"] in ("MTEXT", "TEXT")}
    retr = sum(1 for e in textes_ref if normaliser_texte(e["texte"]) in textes_prod)
    pm_ref = [e for e in textes_ref if est_pm(e["texte"])]
    pm_retr = sum(1 for e in pm_ref if normaliser_texte(e["texte"]) in textes_prod)
    textes_pct = (retr / len(textes_ref)) if textes_ref else 0.0
    pm_pct = (pm_retr / len(pm_ref)) if pm_ref else 0.0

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
        "couverture_calage": couv_calage, "rms_calage_mm": None,
        "couverture_traits": couv_traits, "parasites_pct": parasites,
        "textes_pct": textes_pct, "pm_pct": pm_pct,
        "textes_ref": len(textes_ref), "pm_ref": len(pm_ref),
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
