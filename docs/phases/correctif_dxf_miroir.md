# Correctif — DXF « dessin à l'envers » (étape 0 de la phase Qualité Plans)

Enregistré le 2026-12-11 (consigne utilisateur), à relire avant chaque commit de l'étape 0.

Le DXF produit pour un plan scanné sort retourné de haut en bas (miroir vertical).

Consignes :
- Le dessin à l'envers est un BUG, pas un comportement à conserver. La correction s'applique AUSSI
  au « moteur de plans classique » du Mode expert. Ce moteur ne sert qu'à comparer les futures
  améliorations de qualité (textes, symboles, formes), jamais à reproduire le miroir.
- Vérifier AUSSI le chemin PDF vectoriel.
- Dire depuis quel commit le défaut existe.
- Preuve sur P1B-C-204-037-001.tif : le cartouche doit sortir en bas à droite et
  « STATION MAIRIE DE MONS » se lire à l'endroit. Joindre un rendu PNG du DXF produit
  (ezdxf → matplotlib) à côté du scan.
- Règle tests d'abord (3 preuves). Puis s'arrêter avant l'étape 1 (banc de mesure) et montrer la
  méthode de calage.

Cause (raster) : les entités sont construites en mm = pixels × scale avec y vers le bas (repère
image), puis écrites dans un DXF dont l'axe y est vers le haut → miroir vertical. Correction :
y_mm = (hauteur_px − ligne) × scale. L'overlay « vectorisation en direct » bascule alors
y_vers_haut = True pour rester aligné sur le scan.
