"""Assemblage d'un dossier de plans DXF à partir d'un gabarit (étape 2a).

Importe les blocs et calques d'un gabarit DXF (choisi par l'utilisateur, hors dépôt), pose la
géométrie des plans produits côte à côte dans le modelspace, et crée une présentation A3 par plan
(cadre + fenêtre cadrée sur la ZONE UTILE du plan + cartouche folio rempli). La zone utile est
trouvée sur le plan lui-même (jamais sur une référence) : le contour de feuille, le cartouche du
coin bas-droite et la règle du bas partent sur un calque à part, gelé dans la fenêtre ; le reste
(dessin et légende) est la zone utile. Module isolé dans cad/ : config, ezdxf, numpy seulement.
"""
from config import Config


def _points_entite(e):
    """Points (x, y) d'une entité trait (numpy Nx2), ou None pour un texte / bloc."""
    import math
    import numpy as np
    t = e.dxftype()
    try:
        if t == "LINE":
            return np.array([[e.dxf.start.x, e.dxf.start.y], [e.dxf.end.x, e.dxf.end.y]], float)
        if t == "LWPOLYLINE":
            return np.array([[p[0], p[1]] for p in e.get_points()], float)
        if t == "POLYLINE":
            return np.array([[v.dxf.location.x, v.dxf.location.y] for v in e.vertices], float)
        if t in ("SPLINE", "ARC"):
            return np.array([[p.x, p.y] for p in e.flattening(1.0)], float)
        if t == "CIRCLE":
            cx, cy, r = e.dxf.center.x, e.dxf.center.y, e.dxf.radius
            a = np.linspace(0, 2 * math.pi, 48)
            return np.column_stack([cx + r * np.cos(a), cy + r * np.sin(a)])
    except Exception:
        return None
    return None


def _densifier(points, pas):
    """Rééchantillonne une polyligne à un pas régulier (percentile de zone représentatif)."""
    import math
    import numpy as np
    pts = np.asarray(points, float)
    if len(pts) < 2:
        return pts.reshape(-1, 2)
    out = [pts[0]]
    for a, b in zip(pts[:-1], pts[1:]):
        d = float(np.linalg.norm(b - a))
        n = max(1, int(math.ceil(d / pas)))
        for k in range(1, n + 1):
            out.append(a + (b - a) * (k / n))
    return np.array(out)


def detecter_zone_utile(entites, cfg=None):
    """Classe les traits d'un plan et rend (zone_utile, entités au rebut) — depuis le plan seul.

    Au rebut (à geler dans la fenêtre) : le contour de feuille (couvre presque les deux
    dimensions), les traits collés à un bord, le cartouche du coin bas-droite, la règle fine du
    bas. La zone utile (dessin + légende) est la boîte du reste, rognée d'un percentile pour
    ignorer un trait isolé survivant. Rend ((minx, miny, maxx, maxy), [entités au rebut]).
    """
    import numpy as np
    cfg = cfg or Config
    polys = [(e, _densifier(p, cfg.PLANS_ZONE_PAS)) for e in entites
             for p in (_points_entite(e),) if p is not None and len(p) >= 2]
    if not polys:
        return (0.0, 0.0, 0.0, 0.0), []
    allp = np.vstack([p for _, p in polys])
    gx0, gy0 = float(allp[:, 0].min()), float(allp[:, 1].min())
    gx1, gy1 = float(allp[:, 0].max()), float(allp[:, 1].max())
    W, H = gx1 - gx0, gy1 - gy0
    if W <= 0 or H <= 0:
        return (gx0, gy0, gx1, gy1), []

    roles = {}
    for i, (e, p) in enumerate(polys):
        xs, ys = p[:, 0], p[:, 1]
        dx, dy = xs.max() - xs.min(), ys.max() - ys.min()
        if dx > cfg.PLANS_ZONE_CONTOUR_PLEIN * W and dy > cfg.PLANS_ZONE_CONTOUR_PLEIN * H:
            roles[i] = "cadre"               # contour de feuille (rectangle du cadre)
            continue
        m = cfg.PLANS_ZONE_MARGE_BORD
        parts = [(xs < gx0 + m * W).mean(), (xs > gx1 - m * W).mean(),
                 (ys < gy0 + m * H).mean(), (ys > gy1 - m * H).mean()]
        roles[i] = "cadre" if max(parts) >= cfg.PLANS_ZONE_PART_BORD else "utile"
    for i, (e, p) in enumerate(polys):               # règle du bas : bande basse et fine
        if roles[i] != "utile":
            continue
        ys = p[:, 1]
        if ys.max() < gy0 + cfg.PLANS_REGLE_BANDE * H \
                and (ys.max() - ys.min()) < cfg.PLANS_REGLE_FINESSE * H:
            roles[i] = "regle"
    for i, (e, p) in enumerate(polys):               # cartouche : coin bas-droite
        if roles[i] != "utile":
            continue
        xs, ys = p[:, 0], p[:, 1]
        if xs.min() > gx0 + cfg.PLANS_CARTOUCHE_COIN_X * W \
                and ys.max() < gy0 + cfg.PLANS_CARTOUCHE_COIN_Y * H:
            roles[i] = "cartouche"

    def _bornes_pct(polys_pts):
        pts = np.vstack(polys_pts)
        t = cfg.PLANS_ZONE_TRIM
        return (float(np.quantile(pts[:, 0], t)), float(np.quantile(pts[:, 1], t)),
                float(np.quantile(pts[:, 0], 1 - t)), float(np.quantile(pts[:, 1], 1 - t)))

    def _trait_de_bord(p):
        # long trait droit vertical près du bord gauche/droit, ou horizontal près du bord haut/bas
        xs, ys = p[:, 0], p[:, 1]
        dx, dy = xs.max() - xs.min(), ys.max() - ys.min()
        b, cx, cy = cfg.PLANS_CADRE_BORDURE, float(xs.mean()), float(ys.mean())
        vert = (dy > cfg.PLANS_CADRE_TRAIT_LONG * H and dx < cfg.PLANS_CADRE_TRAIT_DROIT * W
                and (cx < gx0 + b * W or cx > gx1 - b * W))
        horiz = (dx > cfg.PLANS_CADRE_TRAIT_LONG * W and dy < cfg.PLANS_CADRE_TRAIT_DROIT * H
                 and (cy < gy0 + b * H or cy > gy1 - b * H))
        return vert or horiz

    # morceau de cadre resté : long trait droit près d'un bord, hors du cœur du dessin → rebut. Le
    # cœur en percentile garde les traits de bord DANS la masse dense du dessin (rails, poteaux).
    candidats = [i for i, (e, p) in enumerate(polys) if roles[i] == "utile" and _trait_de_bord(p)]
    coeur = [p for i, (e, p) in enumerate(polys) if roles[i] == "utile" and i not in candidats]
    base = coeur or [p for i, (e, p) in enumerate(polys) if roles[i] == "utile"]
    if base and candidats:
        cz = _bornes_pct(base)
        for i in candidats:
            xs, ys = polys[i][1][:, 0], polys[i][1][:, 1]
            cx, cy = float(xs.mean()), float(ys.mean())
            if cx < cz[0] or cx > cz[2] or cy < cz[1] or cy > cz[3]:
                roles[i] = "cadre"

    utile = [p for i, (e, p) in enumerate(polys) if roles[i] == "utile"]
    zone = _bornes_pct(utile) if utile else (gx0, gy0, gx1, gy1)

    # 2e passage : trait fin près d'un bord et ENTIÈREMENT au-delà de la zone utile (pointillé de
    # cadre resté juste hors du dessin). 3e passage : bordure du cadre AU BORD même de la zone qui
    # DÉBORDE au-delà (monte dans le haut) — la légende, en retrait du bord, n'y touche pas.
    b, dr = cfg.PLANS_CADRE_BORDURE, cfg.PLANS_CADRE_TRAIT_DROIT
    tz, deb = cfg.PLANS_CADRE_BORD_ZONE, cfg.PLANS_CADRE_DEBORD
    zx0, zy0, zx1, zy1 = zone
    for i, (e, p) in enumerate(polys):
        if roles[i] != "utile":
            continue
        xs, ys = p[:, 0], p[:, 1]
        dx, dy = xs.max() - xs.min(), ys.max() - ys.min()
        cx, cy = float(xs.mean()), float(ys.mean())
        fin_v, fin_h = dx < dr * W, dy < dr * H
        hors_v = fin_v and ((xs.min() > zx1 and cx > gx1 - b * W)
                            or (xs.max() < zx0 and cx < gx0 + b * W))
        hors_h = fin_h and ((ys.min() > zy1 and cy > gy1 - b * H)
                            or (ys.max() < zy0 and cy < gy0 + b * H))
        bord_v = fin_v and (abs(cx - zx0) < tz * W or abs(cx - zx1) < tz * W) \
            and (ys.max() > zy1 + deb * H or ys.min() < zy0 - deb * H)
        bord_h = fin_h and (abs(cy - zy0) < tz * H or abs(cy - zy1) < tz * H) \
            and (xs.max() > zx1 + deb * W or xs.min() < zx0 - deb * W)
        if hors_v or hors_h or bord_v or bord_h:
            roles[i] = "cadre"

    # 4e passage : rognage par amas — un petit amas isolé en bord de zone (trait de cadre resté,
    # séparé du dessin par un trou) est retiré ; un amas dense (légende) est gardé même séparé.
    utile_pts = [p for i, (e, p) in enumerate(polys) if roles[i] == "utile"]
    if utile_pts:
        up = np.vstack(utile_pts)
        zx0, zx1 = _rogner_amas(up[:, 0], zone[0], zone[2], cfg)
        zy0, zy1 = _rogner_amas(up[:, 1], zone[1], zone[3], cfg)
        zone = (zx0, zy0, zx1, zy1)
        for i, (e, p) in enumerate(polys):          # geler ce qui tombe hors de la zone rognée
            if roles[i] != "utile":
                continue
            cx, cy = float(p[:, 0].mean()), float(p[:, 1].mean())
            if cx < zx0 or cx > zx1 or cy < zy0 or cy > zy1:
                roles[i] = "cadre"

    rebut = [e for i, (e, p) in enumerate(polys) if roles[i] != "utile"]
    return zone, rebut


def _rogner_amas(valeurs, lo, hi, cfg):
    """Rogne [lo, hi] en retirant les petits amas de bord isolés (trait de cadre resté). Un amas
    dense (poids ≥ seuil) est gardé même séparé par un trou ; le contenu principal reste.
    """
    import numpy as np
    if hi <= lo:
        return lo, hi
    pas = cfg.PLANS_AMAS_PAS
    bins = np.arange(lo, hi + pas, pas)
    if len(bins) < 3:
        return lo, hi
    h, _ = np.histogram(valeurs, bins)
    if h.sum() == 0:
        return lo, hi
    dense = h >= max(1, cfg.PLANS_AMAS_SEUIL * h.max())
    gb = int(round(cfg.PLANS_AMAS_TROU / pas))
    amas, i = [], 0                                 # fusionne les cases denses à moins d'un trou
    while i < len(dense):
        if dense[i]:
            j = i
            while j + 1 < len(dense) and dense[j + 1:j + 2 + gb].any():
                j += 1
            amas.append((i, j, h[i:j + 1].sum() / h.sum()))
            i = j + 1
        else:
            i += 1
    if len(amas) < 2:
        return lo, hi
    while len(amas) > 1 and amas[-1][2] < cfg.PLANS_AMAS_POIDS_MIN:   # bord haut
        amas.pop()
    while len(amas) > 1 and amas[0][2] < cfg.PLANS_AMAS_POIDS_MIN:    # bord bas
        amas.pop(0)
    return float(bins[amas[0][0]]), float(bins[amas[-1][1] + 1])


def _layout(doc, nom):
    try:
        return doc.layouts.get(nom)
    except Exception:
        return None


def _est_fenetre_contenu(vp):
    """Vrai pour la fenêtre qui cadre un dessin (centre de vue ≠ centre papier), pas celle
    d'ensemble de la présentation (status 1, vue = papier)."""
    if not vp.dxf.view_height:
        return False
    pc, vcp = vp.dxf.center, vp.dxf.view_center_point
    return abs(pc.x - vcp.x) >= 1 or abs(pc.y - vcp.y) >= 1


def lire_echelle_vue(gabarit_doc, presentations=None, defaut=0.25):
    """Échelle (papier/modèle) des fenêtres de contenu des présentations citées — médiane,
    sinon `defaut`."""
    presentations = presentations or Config.PLANS_PRESENTATIONS_ECHELLE
    echelles = []
    for nom in presentations:
        lay = _layout(gabarit_doc, nom)
        if lay is None:
            continue
        for e in lay:
            if e.dxftype() == "VIEWPORT" and _est_fenetre_contenu(e):
                echelles.append(e.dxf.height / e.dxf.view_height)
    if not echelles:
        return defaut
    echelles.sort()
    return float(echelles[len(echelles) // 2])


def _gabarit_folio(gabarit_doc, presentations, defaut):
    """Lit sur le gabarit : échelle, centre et taille de la fenêtre papier, position du cartouche.
    Replis raisonnables (A3) si une pièce manque."""
    echelle = lire_echelle_vue(gabarit_doc, presentations, defaut)
    vp_center, vp_size, cart_insert = (210.0, 150.0), (380.0, 263.0), (330.0, 10.0)
    for nom in presentations:
        lay = _layout(gabarit_doc, nom)
        if lay is None:
            continue
        vp = next((e for e in lay if e.dxftype() == "VIEWPORT" and _est_fenetre_contenu(e)), None)
        cart = next((e for e in lay if e.dxftype() == "INSERT"
                     and e.dxf.name == Config.PLANS_BLOC_CARTOUCHE_FOLIO), None)
        if vp is not None:
            vp_center = (vp.dxf.center.x, vp.dxf.center.y)
            vp_size = (vp.dxf.width, vp.dxf.height)
            if cart is not None:
                cart_insert = (cart.dxf.insert.x, cart.dxf.insert.y)
            break
    return echelle, vp_center, vp_size, cart_insert


def _echelle_remplissage(zone_w, zone_h, win_w, win_h, echelles=None):
    """Plus grande échelle standard (paper/model) telle que la zone tient dans la fenêtre."""
    echelles = sorted(echelles or Config.PLANS_ECHELLES_STANDARD, reverse=True)
    if zone_w <= 0 or zone_h <= 0:
        return echelles[-1]
    for s in echelles:
        if zone_w * s <= win_w and zone_h * s <= win_h:
            return s
    return echelles[-1]


def _creer_pgdg(cible, gab, champs, nb_folios, cfg):
    """Crée la présentation PGDG (page de garde) : cadre + 133 rempli (NBPAGES calculé) + zone
    industriel + historique (bloc + lignes MTEXT). Positions des blocs LUES sur le gabarit."""
    pg = _layout(gab, cfg.PLANS_PRESENTATION_GARDE)
    if pg is None:
        return
    pos = {e.dxf.name: (e.dxf.insert.x, e.dxf.insert.y) for e in pg if e.dxftype() == "INSERT"}
    lay = cible.layouts.new(cfg.PLANS_PRESENTATION_GARDE)
    for nom in (cfg.PLANS_BLOC_CADRE, cfg.PLANS_BLOC_ZONE_INDUS, cfg.PLANS_BLOC_HISTORIQUE):
        if nom in pos:
            lay.add_blockref(nom, pos[nom])
    c133 = champs.get("cartouche_133", {})
    vals = {tag: c133.get(champ, "") for champ, tag in cfg.PLANS_CARTOUCHE_GARDE_TAGS.items()}
    vals[cfg.PLANS_CARTOUCHE_GARDE_NBPAGES] = str(nb_folios)       # NBPAGES = total des folios
    lay.add_blockref(cfg.PLANS_BLOC_CARTOUCHE_GARDE,
                     pos.get(cfg.PLANS_BLOC_CARTOUCHE_GARDE, (0, 0))).add_auto_attribs(vals)
    hx, hy = pos.get(cfg.PLANS_BLOC_HISTORIQUE, (0, 0))
    for i, ligne in enumerate(champs.get("historique", [])):     # la plus récente en haut
        y = hy + cfg.PLANS_HISTORIQUE_Y0 + i * cfg.PLANS_HISTORIQUE_PAS
        for champ, dx in cfg.PLANS_HISTORIQUE_COLONNES.items():
            txt = ligne.get(champ, "")
            if txt:
                lay.add_mtext(txt, dxfattribs={"insert": (hx + dx, y),
                                               "char_height": cfg.PLANS_HISTORIQUE_HAUTEUR})


def _lire_table_sommaire(gab, cfg):
    """Lit sur le gabarit la table « liste des folios » : lignes Liste_Folio modèles (x, 1re ligne,
    pas, échelle) et entités de la grille + en-têtes (calque dédié) près de ces lignes."""
    gmsp = gab.modelspace()
    refs = [e for e in gmsp if e.dxftype() == "INSERT"
            and e.dxf.name == cfg.PLANS_BLOC_LISTE_FOLIO]
    if not refs:
        return None
    refs.sort(key=lambda e: -e.dxf.insert.y)
    x0, y0 = refs[0].dxf.insert.x, refs[0].dxf.insert.y
    pas = (y0 - refs[-1].dxf.insert.y) / (len(refs) - 1) if len(refs) > 1 else 4.0
    echelle = refs[0].dxf.xscale or 1.0
    xs = [e.dxf.insert.x for e in refs]
    table = [e for e in gmsp if e.dxf.layer == cfg.PLANS_SOMMAIRE_TABLEAU_CALQUE
             and _pres_de(e, min(xs) - 15, y0 - 200 * pas, max(xs) + 300, y0 + 20)]
    table = _sans_trait_isole(table)
    return {"x0": x0, "y0": y0, "pas": pas, "echelle": echelle, "table": table}


def _sans_trait_isole(table):
    """Retire le trait isolé sous le tableau : les traits verticaux du cadre bornent le bas de la
    table ; une entité sous ce bas est le trait parasite."""
    spans = [(e, _points_entite(e)) for e in table]
    avec = [(e, p) for e, p in spans if p is not None and len(p) >= 2]
    if not avec:
        return table
    hauteur = max(p[:, 1].max() for _, p in avec) - min(p[:, 1].min() for _, p in avec)
    verticaux = [p for _, p in avec if p[:, 1].max() - p[:, 1].min() > 0.5 * hauteur]
    if not verticaux:
        return table
    bas = min(float(p[:, 1].min()) for p in verticaux)
    return [e for e, p in spans if p is None or float(p[:, 1].max()) >= bas - 1.0]


def _pres_de(e, xmin, ymin, xmax, ymax):
    import numpy as np
    p = _points_entite(e)
    if p is not None and len(p):
        cx, cy = float(np.mean(p[:, 0])), float(np.mean(p[:, 1]))
    elif e.dxftype() in ("MTEXT", "TEXT", "INSERT"):
        cx, cy = e.dxf.insert.x, e.dxf.insert.y
    else:
        return False
    return xmin <= cx <= xmax and ymin <= cy <= ymax


def _copier_transforme(e, lay, ox, oy, s, cx, cy):
    """Recrée dans l'espace papier `lay` une grille ou un en-tête, à l'échelle `s` autour de
    l'origine (ox, oy), posée au coin (cx, cy) : papier = (modèle − origine) × s + coin."""
    def tr(x, y):
        return (cx + (x - ox) * s, cy + (y - oy) * s)
    t = e.dxftype()
    attribs = {"layer": e.dxf.layer}
    if t == "LINE":
        lay.add_line(tr(e.dxf.start.x, e.dxf.start.y), tr(e.dxf.end.x, e.dxf.end.y),
                     dxfattribs=attribs)
    elif t == "LWPOLYLINE":
        lay.add_lwpolyline([tr(x, y) for x, y in e.get_points("xy")], close=e.closed,
                           dxfattribs=attribs)
    elif t in ("MTEXT", "TEXT"):
        txt = e.text if t == "MTEXT" else e.dxf.text
        h = getattr(e.dxf, "char_height", 2.0) if t == "MTEXT" else getattr(e.dxf, "height", 2.0)
        attribs["char_height"] = h * s
        attribs["insert"] = tr(e.dxf.insert.x, e.dxf.insert.y)
        lay.add_mtext(txt, dxfattribs=attribs)


def _creer_sommaire(cible, gab, champs, plans, cart_insert, cfg):
    """Crée le folio 001 « Liste des folios » : la table (grille + en-têtes) est recopiée du
    gabarit dans l'ESPACE PAPIER (pas de fenêtre sur le modelspace), puis une ligne Liste_Folio par
    folio aux positions lues sur le gabarit ; cadre + cartouche folio (titre rempli)."""
    folios_src = champs.get("folios") or [{} for _ in plans]
    lignes = [(0, cfg.PLANS_DESIGNATION_GARDE, champs.get("indice_garde", "")),
              (cfg.PLANS_FOLIO_SOMMAIRE, cfg.PLANS_DESIGNATION_SOMMAIRE,
               champs.get("indice_sommaire", ""))]
    for i, f in enumerate(folios_src):
        lignes.append((cfg.PLANS_FOLIO_DEPART + i, f.get("designation", ""), f.get("indice", "")))

    lay = cible.layouts.new(cfg.PLANS_PRESENTATION_SOMMAIRE)
    lay.add_blockref(cfg.PLANS_BLOC_CADRE, (0, 0))
    info = _lire_table_sommaire(gab, cfg)
    if info is not None:
        if cfg.PLANS_SOMMAIRE_TABLEAU_CALQUE not in cible.layers:
            cible.layers.add(cfg.PLANS_SOMMAIRE_TABLEAU_CALQUE)
        import numpy as np
        pts = [p for e in info["table"] for p in (_points_entite(e),)
               if p is not None and len(p)]
        tbbox = np.vstack(pts) if pts else np.array([[info["x0"], info["y0"]]])
        ox, oy = float(tbbox[:, 0].min()), float(tbbox[:, 1].max())   # coin haut-gauche (modèle)
        s = cfg.PLANS_SOMMAIRE_TABLEAU_ECHELLE                        # table à l'échelle (×2)
        coinx, coiny = cfg.PLANS_SOMMAIRE_TABLEAU_COIN
        for e in info["table"]:                      # grille + en-têtes → papier, à l'échelle
            _copier_transforme(e, lay, ox, oy, s, coinx, coiny)
        lt = cfg.PLANS_LISTE_FOLIO_TAGS
        for j, (num, desig, ind) in enumerate(lignes):
            px = coinx + (info["x0"] - ox) * s
            py = coiny + (info["y0"] - j * info["pas"] - oy) * s
            lay.add_blockref(cfg.PLANS_BLOC_LISTE_FOLIO, (px, py),
                             dxfattribs={"xscale": info["echelle"] * s,
                                         "yscale": info["echelle"] * s}
                             ).add_auto_attribs({lt["num"]: str(num), lt["designation"]: desig,
                                                 lt["indice"]: ind})

    t = cfg.PLANS_CARTOUCHE_FOLIO_TAGS
    vals = {t["folio"]: cfg.PLANS_FOLIO_FORMAT.format(cfg.PLANS_FOLIO_SOMMAIRE),
            t["indice"]: champs.get("indice_sommaire", ""), t["titre"]: champs.get("titre", ""),
            t["ref"]: champs.get("ref_principal", "")}
    for v in cfg.PLANS_CARTOUCHE_FOLIO_VIDES:
        vals[v] = ""
    lay.add_blockref(cfg.PLANS_BLOC_CARTOUCHE_FOLIO, cart_insert).add_auto_attribs(vals)
    vp = lay.main_viewport()                         # l'ensemble ne montre pas les plans
    if vp is not None:
        vp.frozen_layers = [cfg.PLANS_CALQUE_PLANS, cfg.PLANS_CALQUE_SCAN]


def assembler_dossier(plans, gabarit_path, champs, sortie_path, echelle=None, zones=None,
                      cfg=None, pages_garde=False):
    """Assemble un dossier : importe les blocs du gabarit, pose les plans côte à côte, crée une
    présentation A3 par plan (cadre + fenêtre cadrée sur la zone utile à l'échelle de remplissage
    + cartouche folio rempli). La zone utile et le rebut (contour, cartouche, règle → calque gelé)
    sont trouvés sur chaque plan par `detecter_zone_utile` ; `zones[i]` force la fenêtre d'un plan
    (le banc de mesure), sans changer le tri des calques. `pages_garde` ajoute la PGDG et le folio
    001 « Liste des folios » (étape 2b). Rend le chemin écrit."""
    import ezdxf
    from ezdxf.addons import Importer
    cfg = cfg or Config
    gab = ezdxf.readfile(str(gabarit_path))
    _, vp_center, vp_size, cart_insert = _gabarit_folio(
        gab, cfg.PLANS_PRESENTATIONS_ECHELLE, cfg.PLANS_ECHELLE_VUE_DEFAUT)

    cible = ezdxf.new("R2010")
    cible.header["$INSUNITS"] = 4                   # millimètres
    for calque in (cfg.PLANS_CALQUE_SCAN, cfg.PLANS_CALQUE_PLANS):
        if calque not in cible.layers:
            cible.layers.add(calque)               # PLANS déclaré, JAMAIS gelé globalement
    a_importer = [cfg.PLANS_BLOC_CADRE, cfg.PLANS_BLOC_CARTOUCHE_FOLIO]
    if pages_garde:
        a_importer += [cfg.PLANS_BLOC_CARTOUCHE_GARDE, cfg.PLANS_BLOC_HISTORIQUE,
                       cfg.PLANS_BLOC_ZONE_INDUS, cfg.PLANS_BLOC_LISTE_FOLIO]
    imp = Importer(gab, cible)
    imp.import_blocks([n for n in a_importer if n in gab.blocks])
    imp.finalize()

    msp = cible.modelspace()
    folios = champs.get("folios") or [{} for _ in plans]
    tags = cfg.PLANS_CARTOUCHE_FOLIO_TAGS

    blocs = []
    largeur_max = 0.0
    for i, pth in enumerate(plans):
        pdoc = ezdxf.readfile(str(pth))
        nom_bloc = f"PLAN_{i:03d}"
        blk = cible.blocks.new(nom_bloc)
        imp2 = Importer(pdoc, cible)
        imp2.import_entities(pdoc.modelspace(), blk)
        imp2.finalize()
        zone_auto, rebut = detecter_zone_utile(blk, cfg)
        for e in rebut:                        # contour, cartouche, règle → calque gelé
            e.dxf.layer = cfg.PLANS_CALQUE_SCAN
        zone = zones[i] if zones and i < len(zones) else zone_auto
        blocs.append((nom_bloc, zone))
        largeur_max = max(largeur_max, zone[2] - zone[0])

    # Échelle commune à tous les folios : la plus petite qui fait tenir chaque plan (sinon des
    # folios voisins auraient des échelles différentes, illisible pour la lecture d'un dossier).
    ech = echelle or min(_echelle_remplissage(z[2] - z[0], z[3] - z[1], vp_size[0], vp_size[1])
                         for _, z in blocs)
    for i, (nom_bloc, zone) in enumerate(blocs):
        minx, miny, maxx, maxy = zone
        dx = i * (largeur_max + cfg.PLANS_ECART_PLANS)
        msp.add_blockref(nom_bloc, (dx, 0), dxfattribs={"layer": cfg.PLANS_CALQUE_PLANS})

        folio_str = cfg.PLANS_FOLIO_FORMAT.format(cfg.PLANS_FOLIO_DEPART + i)
        lay = cible.layouts.new(folio_str)
        lay.add_blockref(cfg.PLANS_BLOC_CADRE, (0, 0))
        cx, cy = (minx + maxx) / 2 + dx, (miny + maxy) / 2
        vp = lay.add_viewport(center=vp_center, size=vp_size,
                              view_center_point=(cx, cy), view_height=vp_size[1] / ech)
        vp.frozen_layers = [cfg.PLANS_CALQUE_SCAN]      # ancien cadre/cartouche jamais superposés

        f = folios[i] if i < len(folios) else {}
        vals = {
            tags["folio"]: folio_str,
            tags["indice"]: f.get("indice", ""),
            tags["titre"]: champs.get("titre", ""),
            tags["ref"]: champs.get("ref_principal", ""),
        }
        for t in cfg.PLANS_CARTOUCHE_FOLIO_VIDES:       # écrit « vide », pas le « # » du champ
            vals[t] = ""
        lay.add_blockref(cfg.PLANS_BLOC_CARTOUCHE_FOLIO, cart_insert).add_auto_attribs(vals)

    if pages_garde:                                 # étape 2b : PGDG + folio 001
        nb_folios = 2 + len(plans)                  # PGDG + sommaire + plans
        _creer_pgdg(cible, gab, champs, nb_folios, cfg)
        _creer_sommaire(cible, gab, champs, plans, cart_insert, cfg)
        _ordonner_onglets(cible, cfg)

    cible.saveas(str(sortie_path))
    return str(sortie_path)


def nom_fichier_dossier(champs):
    """Nom du fichier dossier d'après la référence principale de la carte (« P1B….dxf ») ;
    « dossier_plans.dxf » si la référence est vide. Caractères de chemin interdits remplacés."""
    ref = (champs.get("ref_principal") or "").strip()
    if not ref:
        return "dossier_plans.dxf"
    assaini = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in ref)
    return f"{assaini}.dxf"


def compter_folios(dxf_path, cfg=None):
    """Nombre de folios numérotés d'un dossier produit (présentations « 001 », « 002 »… ; la PGDG,
    Model et Layout1 ne comptent pas). Pour l'écran de fin « … · N folios »."""
    import ezdxf
    doc = ezdxf.readfile(str(dxf_path))
    return sum(1 for la in doc.layouts if la.name.isdigit())


def attributs_gabarit(gabarit_path, cfg=None):
    """Champs du dossier à saisir, générés depuis les attributs du cartouche 133 du gabarit (ceux
    qui y sont présents), sans NBPAGES (calculé). Rend la liste des noms de champ (clé → étiquette
    d'attribut) pour construire le formulaire de la carte « Dossier » (2c)."""
    import ezdxf
    cfg = cfg or Config
    gab = ezdxf.readfile(str(gabarit_path))
    bloc = gab.blocks.get(cfg.PLANS_BLOC_CARTOUCHE_GARDE) if cfg.PLANS_BLOC_CARTOUCHE_GARDE \
        in gab.blocks else None
    tags = {a.dxf.tag for a in bloc.query("ATTDEF")} if bloc is not None else set()
    return {champ: tag for champ, tag in cfg.PLANS_CARTOUCHE_GARDE_TAGS.items()
            if not tags or tag in tags}


def reprendre_dossier(dxf_path, cfg=None):
    """Relit un dossier existant (bouton « Reprendre depuis un dossier existant ») : valeurs du
    cartouche 133, titre (136), indices garde/sommaire, désignation + indice par folio, lignes
    d'historique. Rend un `champs` réutilisable par `assembler_dossier`. Ne lève jamais : un
    dossier incomplet rend ce qui est lisible."""
    import ezdxf
    cfg = cfg or Config
    champs = {"cartouche_133": {}, "folios": [], "historique": []}
    try:
        doc = ezdxf.readfile(str(dxf_path))
    except Exception:
        return champs
    champ_par_tag = {tag: champ for champ, tag in cfg.PLANS_CARTOUCHE_GARDE_TAGS.items()}
    pgdg = _layout(doc, cfg.PLANS_PRESENTATION_GARDE)
    if pgdg is not None:
        cart = next((e for e in pgdg if e.dxftype() == "INSERT"
                     and e.dxf.name == cfg.PLANS_BLOC_CARTOUCHE_GARDE), None)
        if cart is not None:
            for a in cart.attribs:
                if a.dxf.tag in champ_par_tag:
                    champs["cartouche_133"][champ_par_tag[a.dxf.tag]] = a.dxf.text
            champs["ref_principal"] = champs["cartouche_133"].get("ref", "")
        champs["historique"] = _relire_historique(pgdg, doc, cfg)

    folios = {}
    for lay in doc.layouts:
        for e in lay:
            if e.dxftype() == "INSERT" and e.dxf.name == cfg.PLANS_BLOC_LISTE_FOLIO:
                at = {a.dxf.tag: a.dxf.text for a in e.attribs}
                lt = cfg.PLANS_LISTE_FOLIO_TAGS
                try:
                    folios[int(at.get(lt["num"], ""))] = (at.get(lt["designation"], ""),
                                                          at.get(lt["indice"], ""))
                except ValueError:
                    continue
    champs["indice_garde"] = folios.get(0, ("", ""))[1]
    champs["indice_sommaire"] = folios.get(cfg.PLANS_FOLIO_SOMMAIRE, ("", ""))[1]
    for num in sorted(n for n in folios if n >= cfg.PLANS_FOLIO_DEPART):
        champs["folios"].append({"designation": folios[num][0], "indice": folios[num][1]})

    som = _layout(doc, cfg.PLANS_PRESENTATION_SOMMAIRE)        # titre = 136 du folio 001
    if som is not None:
        c136 = next((e for e in som if e.dxftype() == "INSERT"
                     and e.dxf.name == cfg.PLANS_BLOC_CARTOUCHE_FOLIO), None)
        if c136 is not None:
            at = {a.dxf.tag: a.dxf.text for a in c136.attribs}
            champs["titre"] = at.get(cfg.PLANS_CARTOUCHE_FOLIO_TAGS["titre"], "")
    return champs


def _relire_historique(pgdg, doc, cfg):
    """Lignes d'historique (MTEXT) du PGDG, regroupées par ligne (y) et réparties en colonnes
    edition / texte / date d'après leur x (offsets du bloc Historique)."""
    hist_ref = next((e for e in pgdg if e.dxftype() == "INSERT"
                     and e.dxf.name == cfg.PLANS_BLOC_HISTORIQUE), None)
    if hist_ref is None:
        return []
    hx = hist_ref.dxf.insert.x
    colonnes = {champ: hx + dx for champ, dx in cfg.PLANS_HISTORIQUE_COLONNES.items()}
    lignes = {}
    for e in pgdg:
        if e.dxftype() != "MTEXT" or not e.text.strip():
            continue
        y = round(e.dxf.insert.y, 1)
        champ = min(colonnes, key=lambda c: abs(colonnes[c] - e.dxf.insert.x))
        lignes.setdefault(y, {})[champ] = e.text
    return [lignes[y] for y in sorted(lignes, reverse=True)]       # plus récente en haut


def _ordonner_onglets(cible, cfg):
    """Supprime la présentation vide par défaut (« Layout1 ») et ordonne les onglets PGDG, 001,
    002, 003… (taborder)."""
    if "Layout1" in cible.layouts:
        cible.layouts.delete("Layout1")
    ordre = [cfg.PLANS_PRESENTATION_GARDE, cfg.PLANS_PRESENTATION_SOMMAIRE]
    autres = sorted(la.name for la in cible.layouts
                    if la.name not in ("Model", *ordre))
    for i, nom in enumerate(ordre + autres):
        if nom in cible.layouts:
            cible.layouts.get(nom).dxf.taborder = i + 1
