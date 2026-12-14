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


def _bbox(msp):
    import ezdxf.bbox
    bb = ezdxf.bbox.extents(msp)
    if not bb.has_data:
        return (0.0, 0.0, 0.0, 0.0)
    return (bb.extmin.x, bb.extmin.y, bb.extmax.x, bb.extmax.y)


def assembler_dossier(plans, gabarit_path, champs, sortie_path, echelle=None, cfg=None):
    """Assemble un dossier : importe les blocs du gabarit, pose les plans côte à côte, crée une
    présentation A3 par plan (cadre + fenêtre + cartouche folio rempli). Rend le chemin écrit."""
    import ezdxf
    from ezdxf.addons import Importer
    cfg = cfg or Config
    gab = ezdxf.readfile(str(gabarit_path))
    ech, vp_center, vp_size, cart_insert = _gabarit_folio(
        gab, cfg.PLANS_PRESENTATIONS_ECHELLE, cfg.PLANS_ECHELLE_VUE_DEFAUT)
    if echelle:
        ech = echelle

    cible = ezdxf.new("R2010")
    cible.header["$INSUNITS"] = 4                   # millimètres
    imp = Importer(gab, cible)
    imp.import_blocks([cfg.PLANS_BLOC_CADRE, cfg.PLANS_BLOC_CARTOUCHE_FOLIO])
    imp.finalize()

    msp = cible.modelspace()
    folios = champs.get("folios") or [{} for _ in plans]
    tags = cfg.PLANS_CARTOUCHE_FOLIO_TAGS

    bboxs = []
    largeur_max = 0.0
    for pth in plans:
        pdoc = ezdxf.readfile(str(pth))
        bb = _bbox(pdoc.modelspace())
        bboxs.append((pdoc, bb))
        largeur_max = max(largeur_max, bb[2] - bb[0])

    for i, (pdoc, bb) in enumerate(bboxs):
        minx, miny, maxx, maxy = bb
        dx = i * (largeur_max + cfg.PLANS_ECART_PLANS)
        nom_bloc = f"PLAN_{i:03d}"
        blk = cible.blocks.new(nom_bloc)
        imp2 = Importer(pdoc, cible)
        imp2.import_entities(pdoc.modelspace(), blk)
        imp2.finalize()
        msp.add_blockref(nom_bloc, (dx, 0))

        folio_str = cfg.PLANS_FOLIO_FORMAT.format(cfg.PLANS_FOLIO_DEPART + i)
        lay = cible.layouts.new(folio_str)
        lay.add_blockref(cfg.PLANS_BLOC_CADRE, (0, 0))
        cx, cy = (minx + maxx) / 2 + dx, (miny + maxy) / 2
        lay.add_viewport(center=vp_center, size=vp_size,
                         view_center_point=(cx, cy), view_height=vp_size[1] / ech)
        f = folios[i] if i < len(folios) else {}
        br = lay.add_blockref(cfg.PLANS_BLOC_CARTOUCHE_FOLIO, cart_insert)
        br.add_auto_attribs({
            tags["folio"]: folio_str,
            tags["indice"]: f.get("indice", ""),
            tags["titre"]: champs.get("titre", ""),
            tags["ref"]: champs.get("ref_principal", ""),
        })

    cible.saveas(str(sortie_path))
    return str(sortie_path)
