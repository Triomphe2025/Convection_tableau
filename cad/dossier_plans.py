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

    rebut = [e for i, (e, p) in enumerate(polys) if roles[i] != "utile"]
    return zone, rebut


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


def _creer_sommaire(cible, champs, plans, vp_center, vp_size, cart_insert, cfg):
    """Crée le folio 001 « Liste des folios » : une ligne Liste_Folio par folio (PGDG, sommaire,
    plans), empilées en model space, cadrées par une fenêtre ; cadre + cartouche folio."""
    msp = cible.modelspace()
    folios_src = champs.get("folios") or [{} for _ in plans]
    lignes = [(0, cfg.PLANS_DESIGNATION_GARDE, champs.get("indice_garde", "")),
              (cfg.PLANS_FOLIO_SOMMAIRE, cfg.PLANS_DESIGNATION_SOMMAIRE,
               champs.get("indice_sommaire", ""))]
    for i, f in enumerate(folios_src):
        lignes.append((cfg.PLANS_FOLIO_DEPART + i, f.get("designation", ""), f.get("indice", "")))
    lt = cfg.PLANS_LISTE_FOLIO_TAGS
    ox, oy = cfg.PLANS_LISTE_FOLIO_ORIGINE
    for j, (num, desig, ind) in enumerate(lignes):
        y = oy + j * cfg.PLANS_LISTE_FOLIO_PAS
        msp.add_blockref(cfg.PLANS_BLOC_LISTE_FOLIO, (ox, y)).add_auto_attribs(
            {lt["num"]: str(num), lt["designation"]: desig, lt["indice"]: ind})
    lay = cible.layouts.new(cfg.PLANS_PRESENTATION_SOMMAIRE)
    lay.add_blockref(cfg.PLANS_BLOC_CADRE, (0, 0))
    y_bas = oy + (len(lignes) - 1) * cfg.PLANS_LISTE_FOLIO_PAS
    hauteur = max(abs(oy - y_bas) + 20, vp_size[1])
    lay.add_viewport(center=vp_center, size=vp_size, view_center_point=(ox + 30, (oy + y_bas) / 2),
                     view_height=hauteur)
    t = cfg.PLANS_CARTOUCHE_FOLIO_TAGS
    vals = {t["folio"]: cfg.PLANS_FOLIO_FORMAT.format(cfg.PLANS_FOLIO_SOMMAIRE),
            t["indice"]: champs.get("indice_sommaire", ""), t["titre"]: champs.get("titre", ""),
            t["ref"]: champs.get("ref_principal", "")}
    for v in cfg.PLANS_CARTOUCHE_FOLIO_VIDES:
        vals[v] = ""
    lay.add_blockref(cfg.PLANS_BLOC_CARTOUCHE_FOLIO, cart_insert).add_auto_attribs(vals)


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
    if cfg.PLANS_CALQUE_SCAN not in cible.layers:
        cible.layers.add(cfg.PLANS_CALQUE_SCAN)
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

    for i, (nom_bloc, zone) in enumerate(blocs):
        minx, miny, maxx, maxy = zone
        dx = i * (largeur_max + cfg.PLANS_ECART_PLANS)
        msp.add_blockref(nom_bloc, (dx, 0))

        ech = echelle or _echelle_remplissage(maxx - minx, maxy - miny, vp_size[0], vp_size[1])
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
        _creer_sommaire(cible, champs, plans, vp_center, vp_size, cart_insert, cfg)

    cible.saveas(str(sortie_path))
    return str(sortie_path)
