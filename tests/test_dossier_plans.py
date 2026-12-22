"""Phase Qualité Plans étape 2a — assemblage d'un dossier depuis un gabarit (cad/dossier_plans).

Gabarit et plans FABRIQUÉS (le vrai gabarit est hors git). Vérifie : échelle de fenêtre lue sur
le gabarit, une présentation A3 par plan (cadre + fenêtre cadrée + cartouche rempli), plans posés
côte à côte dans le modelspace, audit ezdxf propre.
"""
import pytest

ezdxf = pytest.importorskip("ezdxf")

from cad import dossier_plans as dp  # noqa: E402

ECHELLE = 0.25
CART = "136_cartouche_transpole"


def _gabarit_fab(tmp_path):
    doc = ezdxf.new("R2010")
    cadre = doc.blocks.new("CadreA3-h")
    cadre.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    cart = doc.blocks.new(CART)
    cart.add_lwpolyline([(0, 0), (180, 0), (180, 40), (0, 40)], close=True)
    for tag, pos, dft in [("FOLIO", (2, 2), ""), ("INDICE", (2, 10), ""),
                          ("TITRE_DOCUMENT", (2, 18), ""),
                          ("REF_FOURNISSEUR", (2, 26), "#"),   # défaut non vide (comme le vrai)
                          ("REF_PRINCIPAL", (2, 34), "")]:
        cart.add_attdef(tag, pos, text=dft)
    for nom, vc in (("002", (500, 600)), ("003", (1500, 600))):
        lay = doc.layouts.new(nom)
        lay.add_viewport(center=(210, 150), size=(380, 263),
                         view_center_point=vc, view_height=263 / ECHELLE)
        lay.add_blockref(CART, (330, 10))
    # Blocs et présentation PGDG pour l'étape 2b (pages de garde)
    c133 = doc.blocks.new("133_cartouche_transpole")
    c133.add_lwpolyline([(0, 0), (160, 0), (160, 50), (0, 50)], close=True)
    for i, tag in enumerate(["TITRE", "REF_PRINC", "REF_FOUR", "NIV_MAIN", "NOM", "FORMAT",
                             "NBPAGES", "ECHELLE", "ANN_REMPL", "REV", "NOM_VALID", "NOM_DESS"]):
        c133.add_attdef(tag, (2, 2 + i * 3), text="")
    hist = doc.blocks.new("Historique_transpole")
    hist.add_lwpolyline([(0, 0), (180, 0), (180, 20), (0, 20)], close=True)
    doc.blocks.new("Zone industriel").add_lwpolyline([(0, 0), (60, 0), (60, 40), (0, 40)],
                                                     close=True)
    lf = doc.blocks.new("Liste_Folio")
    for i, tag in enumerate(["NUMFOLIO", "DESIGNATION", "INDICE"]):
        lf.add_attdef(tag, (2 + i * 20, 0), text="")
    # Table de la liste des folios (grille + en-têtes) + lignes modèles, en modelspace du gabarit
    m = doc.modelspace()
    for x in (500, 520, 630, 660):              # colonnes de la grille
        m.add_line((x, 400), (x, 480), dxfattribs={"layer": "BYES_TABLEAU"})
    for y in (400, 470, 480):                   # lignes de la grille
        m.add_line((500, y), (660, y), dxfattribs={"layer": "BYES_TABLEAU"})
    for tag, x in (("FOLIO", 505), ("DESIGNATION", 522), ("INDICE", 632)):
        m.add_mtext(tag, dxfattribs={"insert": (x, 476), "char_height": 2,
                                     "layer": "BYES_TABLEAU"})
    m.add_line((500, 395), (600, 395), dxfattribs={"layer": "BYES_TABLEAU"})  # trait isolé
    for j, y in enumerate((468, 464, 460)):     # 3 lignes modèles (pas 4, échelle 0.5)
        m.add_blockref("Liste_Folio", (502, y), dxfattribs={"xscale": 0.5, "yscale": 0.5})
    pgdg = doc.layouts.new("PGDG")
    pgdg.add_blockref("CadreA3-h", (0, 3))
    pgdg.add_blockref("133_cartouche_transpole", (390, 12))
    pgdg.add_blockref("Zone industriel", (209, 72))
    pgdg.add_blockref("Historique_transpole", (390, 276))
    chemin = tmp_path / "gabarit.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_fab(tmp_path, nom, x0):
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_line((x0, 0), (x0 + 300, 0))
    m.add_line((x0, 0), (x0, 150))
    m.add_circle((x0 + 150, 75), 20)
    chemin = tmp_path / nom
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_cartouche(tmp_path):
    """Plan fabriqué : contour de feuille + tunnel central + cartouche hors zone (bas droite)."""
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_lwpolyline([(0, 0), (400, 0), (400, 200), (0, 200)], close=True)   # contour de feuille
    m.add_line((40, 90), (290, 90))
    m.add_line((40, 150), (290, 150))
    m.add_circle((150, 120), 15)
    m.add_lwpolyline([(320, 20), (395, 20), (395, 70), (320, 70)], close=True)   # cartouche
    chemin = tmp_path / "planc.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_complet(tmp_path, nom="plan_complet.dxf"):
    """Plan fabriqué (feuille 420×297) : contour de feuille, dessin central, cartouche bas-droite,
    légende bas-gauche (à GARDER), règle fine du bas. Détection de zone sans référence."""
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    # contour de feuille (ancien cadre du scan) — couvre presque les deux dimensions
    m.add_lwpolyline([(0, 0), (420, 0), (420, 297), (0, 297)], close=True)
    # dessin central (le tunnel), bien à l'intérieur
    for y in (140, 170, 200):
        m.add_line((130, y), (290, y))
    m.add_line((130, 140), (130, 200))
    m.add_line((290, 140), (290, 200))
    # cartouche bas-droite (à exclure) — grille de cases
    for y in (40, 70, 110):
        m.add_line((340, y), (400, y))
    for x in (340, 400):
        m.add_line((x, 40), (x, 110))
    # légende bas-gauche (à GARDER) — inset, pas collée au bord de la feuille
    for y in (40, 70, 110):
        m.add_line((70, y), (150, y))
    for x in (70, 150):
        m.add_line((x, 40), (x, 110))
    # règle graduée du bas (fine, à exclure)
    m.add_line((40, 20), (380, 20))
    chemin = tmp_path / nom
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_cadre_interrompu(tmp_path):
    """Plan fabriqué : dessin central + cadre EN MORCEAUX (pas un contour continu) + deux longs
    traits droits parallèles aux bords, hors du cœur (ils échappaient aux règles de bord)."""
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    # dessin central (le cœur de la zone utile)
    for y in (120, 160, 200):
        m.add_line((120, y), (300, y))
    m.add_line((120, 120), (120, 200))
    m.add_line((300, 120), (300, 200))
    # cadre en morceaux, collé aux bords (bandes de bord étroites)
    m.add_line((4, 10), (4, 150))
    m.add_line((4, 160), (4, 290))
    m.add_line((396, 10), (396, 290))
    m.add_line((10, 296), (200, 296))
    m.add_line((210, 296), (390, 296))
    # longs traits droits près des bords, hors du cœur mais PAS dans la bande de bord étroite
    m.add_line((40, 20), (40, 280))        # vertical long près du bord gauche
    m.add_line((360, 20), (360, 280))      # vertical long près du bord droit
    chemin = tmp_path / "cadre_morceaux.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_amas(tmp_path, bloc_dense=False):
    """Plan fabriqué : dessin dense + (selon `bloc_dense`) un trait de cadre fin isolé OU un
    bloc dense (légende), séparés du dessin par un trou à droite."""
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_line((100, 90), (100, 230))            # cadre de feuille (loin du trou), pour que le
    m.add_line((460, 90), (460, 230))            # trait/bloc soit en plein champ, pas au bord
    for y in range(120, 201, 2):                 # dessin central dense → zone ≈ x[120,300]
        m.add_line((120, y), (300, y))
    for x in range(120, 301, 2):
        m.add_line((x, 120), (x, 200))
    if bloc_dense:                               # bloc dense (légende) après un trou → gardé
        for y in range(120, 201, 2):
            m.add_line((360, y), (430, y))
        for x in range(360, 431, 2):
            m.add_line((x, 120), (x, 200))
    else:                                        # trait de cadre fin isolé après un trou → retiré
        m.add_line((360, 125), (360, 195))       # dans la hauteur du dessin (ne déborde pas)
    chemin = tmp_path / ("amas_bloc.dxf" if bloc_dense else "amas_trait.dxf")
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_pointille(tmp_path):
    """Plan fabriqué : dessin central DENSE + trait POINTILLÉ (tirets courts) collé au bord droit,
    juste au-delà du dessin. Le pointillé doit partir au rebut sans gonfler la zone."""
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    for y in range(120, 201, 2):            # grille dense centrale (pointillé reste minoritaire)
        m.add_line((120, y), (300, y))
    for x in range(120, 301, 2):
        m.add_line((x, 120), (x, 200))
    m.add_line((410, 10), (410, 290))       # bord droit de la feuille (règle de bord → rebut)
    for y0 in range(140, 240, 20):          # pointillé entre le dessin et le bord (2e passage)
        m.add_line((370, y0), (370, y0 + 8))
    chemin = tmp_path / "pointille.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


def _plan_cadre_bords(tmp_path):
    """Plan fabriqué : cadre de feuille + dessin central dense + bordure de cadre PLEINE côté droit
    (toute la hauteur, déborde) + BOUT résiduel en haut à gauche. Les deux au bord de la ZONE mais
    loin du bord de la feuille → relèvent du 3e passage ; tous deux au rebut."""
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_line((100, 90), (100, 250))       # cadre de feuille (bandes de bord)
    m.add_line((400, 90), (400, 250))
    m.add_line((100, 90), (400, 90))
    m.add_line((100, 250), (400, 250))
    for y in range(130, 211, 2):            # grille dense centrale → zone ≈ x[130,290] y[130,210]
        m.add_line((130, y), (290, y))
    for x in range(130, 291, 2):
        m.add_line((x, 130), (x, 210))
    m.add_line((291, 115), (291, 225))      # bordure pleine au bord droit de la zone, déborde
    m.add_line((130, 216), (130, 240))      # bout résiduel en haut à gauche, au bord de la zone
    chemin = tmp_path / "cadre_bords.dxf"
    doc.saveas(str(chemin))
    return str(chemin)


def _entites(chemin):
    return list(ezdxf.readfile(chemin).modelspace())


def _bornes(e):
    """(minx, miny, maxx, maxy) d'une entité trait, via le lecteur de points du module."""
    p = dp._points_entite(e)
    return (p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max())


def _assembler(tmp_path, zones=None):
    gab = _gabarit_fab(tmp_path)
    plans = [_plan_fab(tmp_path, "p1.dxf", 0), _plan_fab(tmp_path, "p2.dxf", 1000)]
    champs = {"titre": "BASSE TENSION TUNNEL", "ref_principal": "P1B.C.PRE.ECL.204.037",
              "folios": [{"indice": "A"}, {"indice": "B"}]}
    sortie = tmp_path / "dossier.dxf"
    dp.assembler_dossier(plans, gab, champs, str(sortie), zones=zones)
    return ezdxf.readfile(str(sortie))


class TestLireEchelle:

    def test_echelle_lue_du_gabarit(self, tmp_path):
        doc = ezdxf.readfile(_gabarit_fab(tmp_path))
        assert abs(dp.lire_echelle_vue(doc) - ECHELLE) < 1e-6


class TestAssembler:

    def test_une_presentation_par_plan(self, tmp_path):
        doc = _assembler(tmp_path)
        noms = [la.name for la in doc.layouts]
        assert "002" in noms and "003" in noms

    def test_folio_cadre_viewport_cartouche_rempli(self, tmp_path):
        doc = _assembler(tmp_path)
        lay = doc.layouts.get("002")
        types = [e.dxftype() for e in lay]
        assert "VIEWPORT" in types
        cadres = [e for e in lay if e.dxftype() == "INSERT" and e.dxf.name == "CadreA3-h"]
        assert cadres, "cadre A3 absent"
        carts = [e for e in lay if e.dxftype() == "INSERT" and e.dxf.name == CART]
        assert carts, "cartouche absent"
        attrs = {a.dxf.tag: a.dxf.text for a in carts[0].attribs}
        assert attrs.get("FOLIO") == "002"
        assert attrs.get("INDICE") == "A"
        assert attrs.get("TITRE_DOCUMENT") == "BASSE TENSION TUNNEL"
        assert attrs.get("REF_PRINCIPAL") == "P1B.C.PRE.ECL.204.037"

    def test_ref_fournisseur_vide(self, tmp_path):
        doc = _assembler(tmp_path)
        cart = next(e for e in doc.layouts.get("002") if e.dxftype() == "INSERT"
                    and e.dxf.name == CART)
        attrs = {a.dxf.tag: a.dxf.text for a in cart.attribs}
        assert attrs.get("REF_FOURNISSEUR") == ""     # vide, pas le « # » par défaut du champ

    def test_plans_cote_a_cote_dans_modelspace(self, tmp_path):
        doc = _assembler(tmp_path)
        refs = [e for e in doc.modelspace() if e.dxftype() == "INSERT"
                and e.dxf.name.startswith("PLAN_")]
        assert len(refs) == 2
        xs = sorted(e.dxf.insert.x for e in refs)
        assert xs[1] - xs[0] >= dp.Config.PLANS_ECART_PLANS     # décalés (pas superposés)

    def test_audit_propre_et_relecture(self, tmp_path):
        doc = _assembler(tmp_path)
        audit = doc.audit()
        assert len(audit.errors) == 0


class TestEchelleRemplissage:

    def test_plus_grande_standard_qui_tient(self, tmp_path):
        # zone 300×100 dans 380×263 : s_exact ≈ 1,27 → plus grande standard ≤ = 1,25.
        assert dp._echelle_remplissage(300, 100, 380, 263) == 1.25

    def test_zone_grande_petite_echelle(self, tmp_path):
        # zone 4000×1000 dans 380×263 : s_exact ≈ 0,095 → 0,05.
        assert dp._echelle_remplissage(4000, 1000, 380, 263) == 0.05


class TestFolioCadrage:

    def test_cartouche_du_scan_gele_et_hors_fenetre(self, tmp_path):
        gab = _gabarit_fab(tmp_path)
        plan = _plan_cartouche(tmp_path)
        champs = {"titre": "T", "ref_principal": "R", "folios": [{"indice": "A"}]}
        sortie = tmp_path / "d.dxf"
        dp.assembler_dossier([plan], gab, champs, str(sortie), zones=[(0, 50, 300, 150)])
        doc = ezdxf.readfile(str(sortie))
        blk = doc.blocks.get("PLAN_000")
        # le cartouche (LWPOLYLINE, hors zone) passe sur SCAN_CARTOUCHE ; le tunnel reste visible
        cart_layers = {e.dxf.layer for e in blk if e.dxftype() == "LWPOLYLINE"}
        tunnel_layers = {e.dxf.layer for e in blk if e.dxftype() in ("LINE", "CIRCLE")}
        assert "SCAN_CARTOUCHE" in cart_layers
        assert "SCAN_CARTOUCHE" not in tunnel_layers
        vp = next(e for e in doc.layouts.get("002") if e.dxftype() == "VIEWPORT"
                  and e.dxf.view_height)
        assert "SCAN_CARTOUCHE" in vp.frozen_layers      # gelé → jamais superposé

    def test_zone_remplit_au_moins_80pct(self, tmp_path):
        gab = _gabarit_fab(tmp_path)
        plan = _plan_cartouche(tmp_path)
        champs = {"titre": "T", "ref_principal": "R", "folios": [{"indice": "A"}]}
        sortie = tmp_path / "d.dxf"
        dp.assembler_dossier([plan], gab, champs, str(sortie), zones=[(0, 50, 300, 150)])
        doc = ezdxf.readfile(str(sortie))
        vp = next(e for e in doc.layouts.get("002") if e.dxftype() == "VIEWPORT"
                  and e.dxf.view_height)
        scale = e_echelle(vp)
        fill = max(300 * scale / vp.dxf.width, 100 * scale / vp.dxf.height)
        assert fill >= 0.8


class TestDetecterZone:
    """Zone utile trouvée sur le plan seul (jamais la référence)."""

    def test_cadre_et_cartouche_sur_scan(self, tmp_path):
        plan = _plan_complet(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        types_scan = {e.dxftype() for e in scan}
        # le contour de feuille (LWPOLYLINE) et des cases du cartouche (LINE) partent au rebut
        assert "LWPOLYLINE" in types_scan
        # au moins une entité du coin bas-droite (cartouche) classée au rebut
        assert any(e.dxftype() == "LINE" and _bornes(e)[0] > 300 for e in scan)

    def test_legende_reste_dans_zone(self, tmp_path):
        plan = _plan_complet(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        minx, miny, maxx, maxy = zone
        # la légende bas-gauche (x70..150, y40..110) est dans la zone utile et PAS au rebut
        assert minx <= 70 + 2 and miny <= 40 + 2
        legende_au_rebut = any(_bornes(e)[2] <= 160 and _bornes(e)[3] <= 115
                               and _bornes(e)[0] >= 65
                               for e in scan if e.dxftype() == "LINE")
        assert not legende_au_rebut

    def test_zone_exclut_le_contour_de_feuille(self, tmp_path):
        plan = _plan_complet(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        minx, miny, maxx, maxy = zone
        # zone utile plus petite que la feuille 420×297 (cadre + règle + cartouche exclus)
        assert maxx - minx < 0.92 * 420
        assert maxy - miny < 0.80 * 297        # le haut de la feuille (y>210) est vide

    def test_regle_du_bas_exclue(self, tmp_path):
        plan = _plan_complet(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        # la règle (y=20) ne tire pas la zone sous la légende (y=40)
        assert zone[1] >= 35

    def test_aucun_morceau_de_cadre_dans_la_zone(self, tmp_path):
        plan = _plan_cadre_interrompu(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        minx, miny, maxx, maxy = zone
        # les deux longs traits droits près des bords (x=40, x=360) sont au rebut, hors de la zone
        assert minx >= 115 and maxx <= 305
        verticaux_rebut = {round(_bornes(e)[0]) for e in scan
                           if e.dxftype() == "LINE" and _bornes(e)[3] - _bornes(e)[1] > 200}
        assert 40 in verticaux_rebut and 360 in verticaux_rebut

    def test_pointille_de_bord_au_rebut(self, tmp_path):
        plan = _plan_pointille(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        # le pointillé (x=370) est hors de la zone (dessin ≤ 300) et ses tirets sont au rebut
        assert zone[2] <= 310
        tirets = [e for e in scan if e.dxftype() == "LINE" and _bornes(e)[0] > 360]
        assert len(tirets) >= 5

    def test_bordure_pleine_et_bout_en_haut_au_rebut(self, tmp_path):
        plan = _plan_cadre_bords(tmp_path)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        xr = {round(_bornes(e)[0]) for e in scan if e.dxftype() == "LINE"}
        assert 291 in xr                         # bordure pleine au bord droit de la zone
        bout = [e for e in scan if e.dxftype() == "LINE" and _bornes(e)[0] == 130
                and _bornes(e)[1] > 213 and _bornes(e)[2] - _bornes(e)[0] < 5]
        assert bout                              # bout résiduel en haut à gauche au rebut
        # le dessin central reste la zone
        assert zone[2] <= 295 and zone[3] <= 213

    def test_amas_trait_isole_retire(self, tmp_path):
        plan = _plan_amas(tmp_path, bloc_dense=False)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        # le trait fin isolé à droite (x=360), séparé par un trou, est hors de la zone et au rebut
        assert zone[2] <= 310
        assert any(e.dxftype() == "LINE" and _bornes(e)[0] > 350 for e in scan)

    def test_amas_bloc_dense_garde(self, tmp_path):
        plan = _plan_amas(tmp_path, bloc_dense=True)
        zone, scan = dp.detecter_zone_utile(_entites(plan))
        # un bloc dense (légende) séparé par un trou est GARDÉ dans la zone (non rogné)
        assert zone[2] >= 395
        # l'intérieur du bloc (x≈380) reste utile (non gelé)
        assert not any(e.dxftype() == "LINE" and 375 < _bornes(e)[0] < 385
                       and _bornes(e)[2] - _bornes(e)[0] < 5 for e in scan)

    def test_assembler_auto_detecte_sans_zones(self, tmp_path):
        # sans zones=, l'assemblage détecte la zone depuis le plan et gèle cadre + cartouche
        gab = _gabarit_fab(tmp_path)
        plan = _plan_complet(tmp_path)
        champs = {"titre": "T", "ref_principal": "R", "folios": [{"indice": "A"}]}
        sortie = tmp_path / "auto.dxf"
        dp.assembler_dossier([plan], gab, champs, str(sortie))
        doc = ezdxf.readfile(str(sortie))
        blk = doc.blocks.get("PLAN_000")
        contour = [e for e in blk if e.dxftype() == "LWPOLYLINE"]
        assert contour and all(e.dxf.layer == "SCAN_CARTOUCHE" for e in contour)
        vp = next(e for e in doc.layouts.get("002") if e.dxftype() == "VIEWPORT"
                  and e.dxf.view_height)
        assert "SCAN_CARTOUCHE" in vp.frozen_layers


def _champs_garde():
    return {
        "titre": "BASSE TENSION TUNNEL", "ref_principal": "P1B.C.PRE.ECL.204.037",
        "cartouche_133": {
            "titre": "BASSE TENSION TUNNEL", "ref": "P1B.C.PRE.ECL.204.037",
            "ref_fournisseur": "", "niveau": "PAS DE NIVEAU", "nom": "P1B....DWG",
            "format": "HF", "echelle": "1/100", "annee": "", "revision": "B",
            "valideur": "KLI", "dessinateur": "BTP INGENIERIE"},
        "historique": [{"edition": "B", "date": "21/07/2026", "texte": "Mise à jour marché"},
                       {"edition": "A", "date": "28/12/1995", "texte": "Passage en recolement"}],
        "indice_garde": "B", "indice_sommaire": "B",
        "folios": [{"indice": "A", "designation": "IMPLANTATION TUNNEL"},
                   {"indice": "A", "designation": "IMPLANTATION TUNNEL"}],
    }


def _assembler_garde(tmp_path):
    gab = _gabarit_fab(tmp_path)
    plans = [_plan_fab(tmp_path, "p1.dxf", 0), _plan_fab(tmp_path, "p2.dxf", 1000)]
    sortie = tmp_path / "dossier_garde.dxf"
    dp.assembler_dossier(plans, gab, _champs_garde(), str(sortie), pages_garde=True)
    return ezdxf.readfile(str(sortie))


class TestPagesGarde:

    def test_pgdg_cartouche_133_rempli(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        pgdg = doc.layouts.get("PGDG")
        cart = next(e for e in pgdg if e.dxftype() == "INSERT"
                    and e.dxf.name == "133_cartouche_transpole")
        at = {a.dxf.tag: a.dxf.text for a in cart.attribs}
        assert at["TITRE"] == "BASSE TENSION TUNNEL"
        assert at["REF_PRINC"] == "P1B.C.PRE.ECL.204.037"
        assert at["REV"] == "B"
        assert at["NOM_DESS"] == "BTP INGENIERIE"

    def test_pgdg_nbpages_calcule(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        cart = next(e for e in doc.layouts.get("PGDG") if e.dxftype() == "INSERT"
                    and e.dxf.name == "133_cartouche_transpole")
        at = {a.dxf.tag: a.dxf.text for a in cart.attribs}
        assert at["NBPAGES"] == "4"          # PGDG + sommaire + 2 plans

    def test_pgdg_historique_et_blocs(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        pgdg = doc.layouts.get("PGDG")
        noms = {e.dxf.name for e in pgdg if e.dxftype() == "INSERT"}
        assert {"CadreA3-h", "Zone industriel", "Historique_transpole"} <= noms
        textes = {e.text for e in pgdg if e.dxftype() == "MTEXT"}
        assert "Mise à jour marché" in textes
        assert "28/12/1995" in textes
        assert "B" in textes and "A" in textes

    def test_sommaire_liste_folio_en_papier(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        f1 = doc.layouts.get("001")
        # lignes Liste_Folio dans l'ESPACE PAPIER du folio 001, PAS en modelspace
        lignes = [e for e in f1 if e.dxftype() == "INSERT" and e.dxf.name == "Liste_Folio"]
        assert len(lignes) == 4
        assert not [e for e in doc.modelspace() if e.dxftype() == "INSERT"
                    and e.dxf.name == "Liste_Folio"]
        # une ligne par folio, dans l'ordre vertical (folio 0 en haut)
        ordre = sorted(lignes, key=lambda e: -e.dxf.insert.y)
        nums = [{a.dxf.tag: a.dxf.text for a in e.attribs}["NUMFOLIO"] for e in ordre]
        assert nums == ["0", "1", "2", "3"]
        rangs = {}
        for e in lignes:
            at = {a.dxf.tag: a.dxf.text for a in e.attribs}
            rangs[at["NUMFOLIO"]] = (at["DESIGNATION"], at["INDICE"])
        assert rangs["0"] == ("PAGE DE GARDE", "B")
        assert rangs["2"] == ("IMPLANTATION TUNNEL", "A")

    def test_sommaire_grille_et_entetes(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        f1 = doc.layouts.get("001")
        # grille + en-têtes recopiées du gabarit (calque BYES_TABLEAU) en espace papier
        grille = [e for e in f1 if e.dxf.layer == "BYES_TABLEAU"
                  and e.dxftype() in ("LINE", "LWPOLYLINE")]
        assert grille
        entetes = {e.text for e in f1 if e.dxftype() == "MTEXT"
                   and e.dxf.layer == "BYES_TABLEAU"}
        assert {"FOLIO", "DESIGNATION", "INDICE"} <= entetes

    def test_sommaire_aucun_plan_visible(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        f1 = doc.layouts.get("001")
        # pas de fenêtre de contenu (le modelspace, donc les plans, n'est pas montré)
        assert not any(e.dxftype() == "VIEWPORT" and dp._est_fenetre_contenu(e) for e in f1)
        # toute fenêtre restante du folio 001 gèle le calque des plans
        for e in f1:
            if e.dxftype() == "VIEWPORT" and e.dxf.view_height:
                assert "PLANS" in (e.frozen_layers or [])

    def test_sommaire_trait_isole_retire(self, tmp_path):
        gab = ezdxf.readfile(_gabarit_fab(tmp_path))
        info = dp._lire_table_sommaire(gab, dp.Config)
        for e in info["table"]:                      # rien sous le cadre (le trait isolé y=395)
            p = dp._points_entite(e)
            if p is not None and len(p) >= 2:
                assert p[:, 1].max() >= 399

    def test_sommaire_table_a_lechelle(self, tmp_path):
        gab = ezdxf.readfile(_gabarit_fab(tmp_path))
        info = dp._lire_table_sommaire(gab, dp.Config)
        xg = [v for e in info["table"] for p in (dp._points_entite(e),)
              if p is not None for v in p[:, 0]]
        larg_gab = max(xg) - min(xg)
        f1 = _assembler_garde(tmp_path).layouts.get("001")
        xf = [v for e in f1 if e.dxf.layer == "BYES_TABLEAU"
              for p in (dp._points_entite(e),) if p is not None for v in p[:, 0]]
        larg_folio = max(xf) - min(xf)
        # table du folio à l'échelle : au moins 90 % de (largeur gabarit × échelle)
        assert larg_folio >= 0.9 * larg_gab * dp.Config.PLANS_SOMMAIRE_TABLEAU_ECHELLE

    def test_calque_plans_declare_non_gele(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        assert "PLANS" in doc.layers
        assert not doc.layers.get("PLANS").is_frozen()

    def test_titre_document_sur_tous_les_folios(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        for nom in ("001", "002", "003"):
            cart = next(e for e in doc.layouts.get(nom) if e.dxftype() == "INSERT"
                        and e.dxf.name == CART)
            at = {a.dxf.tag: a.dxf.text for a in cart.attribs}
            assert at["TITRE_DOCUMENT"] == "BASSE TENSION TUNNEL"

    def test_onglets_ordonnes_sans_layout1(self, tmp_path):
        doc = _assembler_garde(tmp_path)
        noms = [la.name for la in doc.layouts]
        assert "Layout1" not in noms
        ordre = {la.name: la.dxf.taborder for la in doc.layouts if la.name != "Model"}
        assert ordre["PGDG"] < ordre["001"] < ordre["002"] < ordre["003"]

    def test_sans_pages_garde_inchange(self, tmp_path):
        # pages_garde absent (défaut) : aucune présentation PGDG ni Liste_Folio
        gab = _gabarit_fab(tmp_path)
        plans = [_plan_fab(tmp_path, "p1.dxf", 0)]
        sortie = tmp_path / "d.dxf"
        dp.assembler_dossier(plans, gab, {"titre": "T", "ref_principal": "R",
                                          "folios": [{"indice": "A"}]}, str(sortie))
        doc = ezdxf.readfile(str(sortie))
        assert "PGDG" not in [la.name for la in doc.layouts]
        assert not [e for e in doc.modelspace() if e.dxftype() == "INSERT"
                    and e.dxf.name == "Liste_Folio"]


def _plan_grand(tmp_path, nom, x0):
    # Plan nettement plus large → impose une échelle de remplissage plus petite que _plan_fab.
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    m.add_line((x0, 0), (x0 + 1500, 0))
    m.add_line((x0, 0), (x0, 400))
    chemin = tmp_path / nom
    doc.saveas(str(chemin))
    return str(chemin)


class TestEchelleCommune:
    """Retouche : tous les folios partagent la même échelle (la plus petite qui fait tenir)."""

    def test_meme_echelle_pour_tous_les_folios(self, tmp_path):
        gab = _gabarit_fab(tmp_path)
        plans = [_plan_fab(tmp_path, "p1.dxf", 0),            # petit → échelle large tout seul
                 _plan_grand(tmp_path, "p2.dxf", 3000)]       # grand → impose l'échelle commune
        sortie = tmp_path / "d.dxf"
        dp.assembler_dossier(plans, gab, {"folios": [{"indice": "A"}, {"indice": "A"}]},
                             str(sortie))
        doc = ezdxf.readfile(str(sortie))
        vp2 = next(e for e in doc.layouts.get("002") if e.dxftype() == "VIEWPORT"
                   and e.dxf.view_height)
        vp3 = next(e for e in doc.layouts.get("003") if e.dxftype() == "VIEWPORT"
                   and e.dxf.view_height)
        assert abs(e_echelle(vp2) - e_echelle(vp3)) < 1e-9     # même échelle sur tous les folios
        # …et c'est la plus PETITE (celle du grand plan) : le petit plan seul tiendrait à > 1,0.
        assert e_echelle(vp2) < 1.0


class TestNomFichierDossier:
    """Retouche : le dossier est nommé d'après la référence principale (sinon le défaut)."""

    def test_depuis_la_reference(self):
        assert dp.nom_fichier_dossier({"ref_principal": "P1B.C.PRE.ECL.204.037"}) \
            == "P1B.C.PRE.ECL.204.037.dxf"

    def test_reference_vide_defaut(self):
        assert dp.nom_fichier_dossier({"ref_principal": ""}) == "dossier_plans.dxf"
        assert dp.nom_fichier_dossier({}) == "dossier_plans.dxf"

    def test_caracteres_interdits_assainis(self):
        nom = dp.nom_fichier_dossier({"ref_principal": "A/B:C*D"})
        assert nom.endswith(".dxf")
        assert not any(c in nom for c in '<>:"/\\|?*')      # aucun caractère de chemin interdit


class TestCompterFolios:
    """Nombre de folios numérotés d'un dossier produit (pour l'écran de fin, finition 2c-bis)."""

    def test_compter_folios_exclut_la_pgdg(self, tmp_path):
        _assembler_garde(tmp_path)                 # écrit dossier_garde.dxf (PGDG, 001, 002, 003)
        assert dp.compter_folios(str(tmp_path / "dossier_garde.dxf")) == 3   # 001, 002, 003

    def test_compter_folios_sans_pages_garde(self, tmp_path):
        gab = _gabarit_fab(tmp_path)
        plans = [_plan_fab(tmp_path, "p1.dxf", 0), _plan_fab(tmp_path, "p2.dxf", 1000)]
        sortie = tmp_path / "d.dxf"
        dp.assembler_dossier(plans, gab, {"titre": "T", "ref_principal": "R",
                                          "folios": [{"indice": "A"}, {"indice": "A"}]},
                             str(sortie))
        assert dp.compter_folios(str(sortie)) == 2        # 002, 003 (pas de PGDG ni sommaire)


class TestFormulaireDossier:
    """Champs générés depuis le gabarit + relecture d'un dossier existant (2c, parties pures)."""

    def test_attributs_gabarit(self, tmp_path):
        champs = dp.attributs_gabarit(_gabarit_fab(tmp_path))
        # champs du 133 présents dans le gabarit (sans NBPAGES, calculé)
        assert "ref" in champs and "revision" in champs and "dessinateur" in champs
        assert "nbpages" not in champs

    def test_reprendre_dossier(self, tmp_path):
        gab = _gabarit_fab(tmp_path)
        plans = [_plan_fab(tmp_path, "p1.dxf", 0), _plan_fab(tmp_path, "p2.dxf", 1000)]
        sortie = tmp_path / "dossier_garde.dxf"
        dp.assembler_dossier(plans, gab, _champs_garde(), str(sortie), pages_garde=True)
        champs = dp.reprendre_dossier(str(sortie))
        assert champs["cartouche_133"]["ref"] == "P1B.C.PRE.ECL.204.037"
        assert champs["cartouche_133"]["revision"] == "B"
        assert champs["titre"] == "BASSE TENSION TUNNEL"
        assert champs["indice_garde"] == "B"
        assert champs["folios"][0]["designation"] == "IMPLANTATION TUNNEL"
        assert champs["folios"][0]["indice"] == "A"
        hist = champs["historique"]
        assert hist and hist[0]["edition"] == "B"
        assert hist[0]["texte"] == "Mise à jour marché"
        assert hist[0]["date"] == "21/07/2026"


def e_echelle(vp):
    return vp.dxf.height / vp.dxf.view_height
