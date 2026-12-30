"""OCR des textes d'un plan scanné → entités TEXT éditables (calque TEXTE, étape 3).

Les petits composants écartés de la géométrie (``text_mask``) sont regroupés en mots/lignes
orientés (dilatation + rectangle de surface minimale), lus par Tesseract sur l'image redressée,
et posés en TEXT (texte, position mm, hauteur mm, angle ; textes verticaux redressés). Des motifs
connus (« PM 805 », « PR 25.11 », numéros…) corroborent la lecture ; tout texte peu sûr est listé
pour la relecture (``<plan>_textes_a_relire.json``). Les pixels de texte ne sont jamais vectorisés,
donc pas de traits parasites sur la géométrie.

Module pur : cv2 / numpy / pytesseract en imports paresseux ; la fonction OCR est injectable
(``ocr_fn``) pour des tests déterministes sans Tesseract.
"""
import math
import re

from config import Config


def _px_to_mm(px, dpi):
    return float(px) * 25.4 / float(dpi)


def est_pm(texte):
    """Vrai si le texte est un point métrique coté (« PM 805 », « PM 823.9974 »)."""
    return bool(re.match(r"^\s*PM\s*\d", (texte or "").upper()))


def motif_connu(texte, motifs):
    """Vrai si le texte correspond à un motif connu (PM, PR, numéro, câble…)."""
    t = (texte or "").strip().upper()
    if not t:
        return False
    return any(re.search(m, t, re.IGNORECASE) for m in motifs)


def _est_etiquette(texte, cfg):
    """Vrai si le texte (ponctuation et casse ignorées) est une étiquette courte connue."""
    t = re.sub(r"[^0-9A-Za-zÀ-ÿ]", "", (texte or "")).upper()
    return bool(t) and t in {e.upper() for e in getattr(cfg, "PLANS_OCR_ETIQUETTES", ())}


def _rect_lecture(rect):
    """De cv2.minAreaRect → (cx, cy, longueur, hauteur, angle_deg) en repère lecture : le texte
    court le long de la longueur, ``hauteur`` = taille des caractères, ``angle`` dans (-90, 90]."""
    (cx, cy), (rw, rh), ang = rect
    if rw < rh:                       # la longue dimension est la ligne de texte
        rw, rh = rh, rw
        ang += 90.0
    while ang > 90.0:
        ang -= 180.0
    while ang <= -90.0:
        ang += 180.0
    return cx, cy, rw, rh, ang


def _coin_insertion(cx, cy, longueur, hauteur, angle_deg):
    """Point d'insertion (bas-gauche du texte redressé) en pixels, pour poser le TEXT."""
    a = math.radians(angle_deg)
    # vecteurs unitaires de la ligne (u) et de la hauteur vers le haut-image (v)
    ux, uy = math.cos(a), math.sin(a)
    vx, vy = -math.sin(a), math.cos(a)
    # coin bas-gauche = centre - longueur/2 le long de u - hauteur/2 le long de v
    x = cx - (longueur / 2.0) * ux - (hauteur / 2.0) * vx
    y = cy - (longueur / 2.0) * uy - (hauteur / 2.0) * vy
    return x, y


def _tirets_axe(m, dpi, cfg):
    """Masque des pixels de tirets d'axe à retirer : composants très allongés, très fins et
    ALIGNÉS (au moins deux quasi-colinéaires de même orientation) — sinon lus comme des lettres.
    Un composant isolé n'est jamais retiré (l'alignement est requis)."""
    import cv2
    import numpy as np
    ep_max = cfg.PLANS_OCR_TIRET_EPAISSEUR_MAX_MM * dpi / 25.4
    lo_min = cfg.PLANS_OCR_TIRET_LONGUEUR_MIN_MM * dpi / 25.4
    ratio_min = cfg.PLANS_OCR_TIRET_RATIO_MIN
    # Boîte de chaque composant (connectedComponentsWithStats) : on travaille sur son rognage, pas
    # sur toute l'image à chaque étiquette (np.where global = O(image × composants)).
    nb, labels, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    cands = []
    for lab in range(1, nb):
        if stats[lab, cv2.CC_STAT_AREA] < 3:
            continue
        x, y = int(stats[lab, cv2.CC_STAT_LEFT]), int(stats[lab, cv2.CC_STAT_TOP])
        w, h = int(stats[lab, cv2.CC_STAT_WIDTH]), int(stats[lab, cv2.CC_STAT_HEIGHT])
        ys, xs = np.where(labels[y:y + h, x:x + w] == lab)
        pts = np.column_stack([xs + x, ys + y]).astype(np.int32)
        cx, cy, longueur, ep, angle = _rect_lecture(cv2.minAreaRect(pts))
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
            # distance du centre j à l'axe passant par le centre i (orientation ai)
            perp = abs(-(cxj - cxi) * math.sin(a) + (cyj - cyi) * math.cos(a))
            if perp <= tol_perp:
                confirmes.add(cands[i][0])
                confirmes.add(cands[j][0])
    for lab in confirmes:
        x, y = int(stats[lab, cv2.CC_STAT_LEFT]), int(stats[lab, cv2.CC_STAT_TOP])
        w, h = int(stats[lab, cv2.CC_STAT_WIDTH]), int(stats[lab, cv2.CC_STAT_HEIGHT])
        tirets[y:y + h, x:x + w][labels[y:y + h, x:x + w] == lab] = 1
    return tirets


def regrouper_zones(text_mask, dpi, cfg=None):
    """Regroupe les pixels de texte en zones de mot/ligne orientées.

    Rend une liste de dict : ``rect`` (cx, cy, longueur, hauteur, angle px/deg), ``box`` (x,y,w,h
    px englobant droit), ``aire``. Fusionne les lettres voisines par dilatation ; écarte
    les zones trop basses (bruit) ou trop hautes (géométrie)."""
    cfg = cfg or Config
    import cv2
    import numpy as np
    m = (np.asarray(text_mask) > 0).astype(np.uint8)
    if m.ndim != 2 or m.sum() == 0:
        return []
    if getattr(cfg, "PLANS_OCR_TIRETS_ECARTES", False):
        tirets = _tirets_axe(m, dpi, cfg)
        m = np.where(tirets > 0, 0, m).astype(np.uint8)
        if m.sum() == 0:
            return []
    dilate_px = max(1, int(round(cfg.PLANS_OCR_DILATE_MM * dpi / 25.4)))
    # Noyau carré : fusionne les lettres d'un mot horizontal ET vertical (le sens n'est pas connu
    # avant le regroupement). La hauteur de caractère reste mesurée sur les pixels réels.
    noyau = cv2.getStructuringElement(cv2.MORPH_RECT, (dilate_px, dilate_px))
    fusion = cv2.dilate(m, noyau, iterations=1)
    # Boîte de chaque groupe fusionné : la dilatation ne fait que croître, donc tous les pixels de
    # texte réels du groupe tiennent dans sa boîte — on les lit là, pas sur toute l'image.
    nb, labels, stats, _ = cv2.connectedComponentsWithStats(fusion, connectivity=8)
    h_min = cfg.PLANS_OCR_HAUTEUR_MIN_MM * dpi / 25.4
    h_max = cfg.PLANS_OCR_HAUTEUR_MAX_MM * dpi / 25.4
    zones = []
    for lab in range(1, nb):
        bx, by = int(stats[lab, cv2.CC_STAT_LEFT]), int(stats[lab, cv2.CC_STAT_TOP])
        bw, bh = int(stats[lab, cv2.CC_STAT_WIDTH]), int(stats[lab, cv2.CC_STAT_HEIGHT])
        sub = (labels[by:by + bh, bx:bx + bw] == lab) & (m[by:by + bh, bx:bx + bw] > 0)
        ys, xs = np.where(sub)                           # pixels de texte réels de ce groupe
        if len(xs) < 3:
            continue
        xs = xs + bx
        ys = ys + by
        pts = np.column_stack([xs, ys]).astype(np.int32)
        cx, cy, longueur, hauteur, angle = _rect_lecture(cv2.minAreaRect(pts))
        if hauteur < h_min or hauteur > h_max:
            continue
        x0, y0, w0, h0 = int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), \
            int(ys.max() - ys.min() + 1)
        zones.append({"rect": (cx, cy, longueur, hauteur, angle),
                      "box": (x0, y0, w0, h0), "aire": int(len(xs))})
    return zones


def _rogner_redresse(image_grise, zone, cfg):
    """Rogne la zone de l'image grise et la redresse à l'horizontale (pour Tesseract)."""
    import cv2
    import numpy as np
    cx, cy, longueur, hauteur, angle = zone["rect"]
    marge = cfg.PLANS_OCR_MARGE_PX
    img = np.asarray(image_grise)
    h_img, w_img = img.shape[:2]
    lw = int(round(longueur / 2.0)) + marge
    lh = int(round(hauteur / 2.0)) + marge
    x1, x2 = max(0, int(cx) - lw), min(w_img, int(cx) + lw)
    y1, y2 = max(0, int(cy) - lh), min(h_img, int(cy) + lh)
    if x2 <= x1 or y2 <= y1:
        return None
    # warpAffine ne borne que la boucle de sortie : un pixel de sortie ne dépend que de M et de la
    # source, pas de dsize. On garde M STRICTEMENT inchangée (même calcul interne, bit pour bit)
    # et on ne calcule que le bloc (x2, y2) au lieu de toute l'image, puis on rogne la fenêtre.
    # Translater M changerait l'arithmétique interne de warpAffine (écarts d'un pixel çà et là).
    M = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
    bloc = cv2.warpAffine(img, M, (x2, y2), flags=cv2.INTER_CUBIC, borderValue=255)
    return bloc[y1:y2, x1:x2]


def _ocr_tesseract(crop, psm):
    """Lit un rognage redressé par Tesseract → (texte, confiance 0..100). Ne lève jamais."""
    try:
        import numpy as np
        import pytesseract
        chemin = Config.TESSERACT_PATH
        if chemin:
            pytesseract.pytesseract.tesseract_cmd = chemin
        cfg = f"--psm {int(psm)}"
        data = pytesseract.image_to_data(crop, lang=Config.OCR_LANGUAGE, config=cfg,
                                         output_type=pytesseract.Output.DICT)
        mots, confs = [], []
        for mot, c in zip(data.get("text", []), data.get("conf", [])):
            mot = (mot or "").strip()
            try:
                c = float(c)
            except (TypeError, ValueError):
                c = -1.0
            if mot and c >= 0:
                mots.append(mot)
                confs.append(c)
        if not mots:
            return "", 0.0
        return " ".join(mots), float(np.mean(confs))
    except Exception:
        return "", 0.0


def entites_texte(text_mask, image_grise, dpi, h_px, ocr_fn=None, cfg=None,
                  dossier_relire=None, nom=None):
    """Zones de texte → (entités TEXT, liste « à relire »).

    Chaque zone est redressée puis lue (``ocr_fn(crop) -> (texte, confiance)`` ; Tesseract par
    défaut). Un TEXT est posé pour tout texte non vide (geometry {text, x, y, size, angle} en mm,
    y vers le haut) ; les textes sous le seuil de confiance et non corroborés par un motif connu
    vont dans « à relire » (avec l'image de la zone si ``dossier_relire``)."""
    cfg = cfg or Config
    ocr_fn = ocr_fn or (lambda crop: _ocr_tesseract(crop, cfg.PLANS_OCR_PSM))
    scale = 25.4 / float(dpi)
    zones = regrouper_zones(text_mask, dpi, cfg)
    from .models import CadEntity, EntityKind
    entites, a_relire = [], []
    for i, zone in enumerate(zones):
        crop = _rogner_redresse(image_grise, zone, cfg)
        if crop is None:
            continue
        texte, conf = ocr_fn(crop)
        texte = (texte or "").strip()
        cx, cy, longueur, hauteur, angle = zone["rect"]
        x_ins, y_ins = _coin_insertion(cx, cy, longueur, hauteur, angle)
        x_mm = x_ins * scale
        y_mm = (h_px - y_ins) * scale               # DXF : y vers le haut
        taille_mm = max(hauteur * scale, 0.5)
        connu = motif_connu(texte, cfg.PLANS_OCR_MOTIFS)
        # Une lecture de 1-2 caractères, peu sûre et sans appui (ni étiquette connue ni motif) est
        # du bruit : on ne la pose pas, on la laisse seulement en « à relire ».
        court = len(re.sub(r"\s+", "", texte)) <= 2
        peu_sur = conf < cfg.PLANS_OCR_SEUIL_CONFIANCE
        rejet_court = (court and peu_sur and not connu
                       and not _est_etiquette(texte, cfg))
        if texte and not rejet_court:
            ent = CadEntity(
                kind=EntityKind.MTEXT,       # comme la référence (textes de plan en MTEXT)
                geometry={"text": texte, "x": x_mm, "y": y_mm,
                          "size": taille_mm, "angle": angle},
                layer=cfg.PLANS_OCR_CALQUE,
                confidence=float(conf) / 100.0,
            )
            entites.append(ent)
        douteux = (not texte) or (conf < cfg.PLANS_OCR_SEUIL_CONFIANCE and not connu)
        if douteux:
            image_zone = None
            if dossier_relire is not None:
                image_zone = _ecrire_zone(crop, dossier_relire, nom, i)
            a_relire.append({
                "texte": texte, "confiance": round(float(conf), 1),
                "x": zone["box"][0], "y": zone["box"][1],
                "w": zone["box"][2], "h": zone["box"][3],
                "angle": round(angle, 1), "image": image_zone,
            })
    return entites, a_relire


def _ecrire_zone(crop, dossier, nom, i):
    """Écrit l'image d'une zone « à relire » ; rend son chemin (ou None)."""
    try:
        from pathlib import Path

        import cv2
        d = Path(dossier)
        d.mkdir(parents=True, exist_ok=True)
        chemin = d / f"{nom or 'plan'}_zone_{i:04d}.png"
        if cv2.imwrite(str(chemin), crop):
            return str(chemin)
    except Exception:
        return None
    return None
