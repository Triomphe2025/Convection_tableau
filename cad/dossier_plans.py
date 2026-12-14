"""Assemblage d'un dossier de plans DXF à partir d'un gabarit (étape 2a).

Importe les blocs et calques d'un gabarit DXF (choisi par l'utilisateur, hors dépôt), pose la
géométrie des plans produits côte à côte dans le modelspace, et crée une présentation A3 par plan
(cadre + fenêtre cadrée à l'échelle lue sur le gabarit + cartouche folio rempli). Module isolé
dans cad/ : il n'importe que config et ezdxf, aucun autre module du projet.
"""
from config import Config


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


def _bbox(entites):
    import ezdxf.bbox
    bb = ezdxf.bbox.extents(entites)
    if not bb.has_data:
        return (0.0, 0.0, 0.0, 0.0)
    return (bb.extmin.x, bb.extmin.y, bb.extmax.x, bb.extmax.y)


def _echelle_remplissage(zone_w, zone_h, win_w, win_h, echelles=None):
    """Plus grande échelle standard (paper/model) telle que la zone tient dans la fenêtre."""
    echelles = sorted(echelles or Config.PLANS_ECHELLES_STANDARD, reverse=True)
    if zone_w <= 0 or zone_h <= 0:
        return echelles[-1]
    for s in echelles:
        if zone_w * s <= win_w and zone_h * s <= win_h:
            return s
    return echelles[-1]


def _hors_zone(centre, zone):
    """Vrai si le centre (x, y) est en dehors de la zone utile (minx, miny, maxx, maxy)."""
    x, y = centre
    minx, miny, maxx, maxy = zone
    return x < minx or x > maxx or y < miny or y > maxy


def _repartir_calque_scan(blk, zone, calque_scan):
    """Met sur `calque_scan` les entités du bloc dont le centre est hors de la zone utile
    (ancien cadre, ancien cartouche, règle du bas) — gelées ensuite dans la fenêtre."""
    import ezdxf.bbox
    for e in list(blk):
        bb = ezdxf.bbox.extents([e])
        if bb.has_data and _hors_zone((bb.center.x, bb.center.y), zone):
            e.dxf.layer = calque_scan


def assembler_dossier(plans, gabarit_path, champs, sortie_path, echelle=None, zones=None,
                      cfg=None):
    """Assemble un dossier : importe les blocs du gabarit, pose les plans côte à côte, crée une
    présentation A3 par plan (cadre + fenêtre cadrée sur la zone utile à l'échelle de remplissage
    + cartouche folio rempli). `zones[i]` = zone utile du plan i (minx,miny,maxx,maxy), sinon la
    boîte englobante. Rend le chemin écrit."""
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
    imp = Importer(gab, cible)
    imp.import_blocks([cfg.PLANS_BLOC_CADRE, cfg.PLANS_BLOC_CARTOUCHE_FOLIO])
    imp.finalize()

    msp = cible.modelspace()
    folios = champs.get("folios") or [{} for _ in plans]
    tags = cfg.PLANS_CARTOUCHE_FOLIO_TAGS

    plans_info = []
    largeur_max = 0.0
    for i, pth in enumerate(plans):
        pdoc = ezdxf.readfile(str(pth))
        zone = zones[i] if zones and i < len(zones) else _bbox(pdoc.modelspace())
        plans_info.append((pdoc, zone))
        largeur_max = max(largeur_max, zone[2] - zone[0])

    for i, (pdoc, zone) in enumerate(plans_info):
        minx, miny, maxx, maxy = zone
        dx = i * (largeur_max + cfg.PLANS_ECART_PLANS)
        nom_bloc = f"PLAN_{i:03d}"
        blk = cible.blocks.new(nom_bloc)
        imp2 = Importer(pdoc, cible)
        imp2.import_entities(pdoc.modelspace(), blk)
        imp2.finalize()
        _repartir_calque_scan(blk, zone, cfg.PLANS_CALQUE_SCAN)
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

    cible.saveas(str(sortie_path))
    return str(sortie_path)
