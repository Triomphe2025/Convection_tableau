# Phase — Qualité Plans → DXF (dossiers tunnel)

Enregistre d'abord ce prompt mot pour mot dans docs/phases/phase_plans_qualite.md (committé sur la branche) et relis-le avant chaque commit.

Contexte : la conversion Plans → DXF sert à produire des dossiers comme P1B.C.PRE.ECL.204.037
(tunnel Mairie de Mons → Mons Sarts). Aujourd'hui je redessine presque tout dans AutoCAD. Comparaison
d'un DXF produit par l'appli (plan 001) avec mon DXF final :
- l'appli : ~1 000 SPLINE sur un seul calque GEOMETRIE, 11 polylignes, 0 texte, 0 ligne, 0 cercle,
  0 bloc, dessin retourné de haut en bas ;
- mon final (3 bandes : en haut le plan 001, au milieu le plan 002, en bas la vue d'ensemble) :
  760 MTEXT (dont 176 points métriques « PM 805 », « PM 823.9974 »… qui sont écrits sur le scan),
  676 LINE, 332 CIRCLE, 21 ARC, ~250 LWPOLYLINE, 361 SPLINE (seulement les vraies courbes), 60 HATCH,
  blocs de ma bibliothèque (« ECLAIRAGE DE CIRCULATION EN TUNNEL », « ECLAIRAGE DE JALONNEMENT EN
  TUNNEL », « ECLAIRAGE DES RUPTEURS D'URGENCE », « PRISE DE COURANT EN TUNNEL », « EP », « J »), calques
  d'entreprise (GEOMETRIE, TEXTE, Eclairage, BYES_Cartouche, BYES_TABLEAU, BYES_cadre impression…) ;
- mise en dossier : présentations PGDG (page de garde : cartouche Transpole, historique des éditions,
  échelle, nombre de folios), 001 (liste des folios), 002 et 003 (un folio A3 par scan avec le cadre
  CadreA3-h et le cartouche), 004 (vue d'ensemble des deux scans raccordés). Les blocs de ces modèles
  sont dans mon DXF final.
La forme du dossier change peu d'un projet à l'autre.

Données de référence (données client) : P1B-C-204-037-001.tif, P1B-C-204-037-002.tif et
P1B.C.PRE.ECL.204.037.dxf. Range-les dans references/plans_valides/P1B-C-204-037/, ajoute ce dossier
au .gitignore comme references/excels_valides/, et ne les commite jamais. Demande-moi leur chemin si
tu ne les trouves pas. Les tests du dépôt utilisent des plans fabriqués ; la mesure sur les vrais
fichiers se fait en local.

Avancement : une étape à la fois. À la fin de chaque étape, tu t'arrêtes, tu donnes le score du banc
de mesure avant et après, et tu attends mon accord. L'ancien moteur reste disponible (Mode expert :
« moteur de plans classique ») pour comparer. La règle « mêmes DXF » ne s'applique plus aux plans dans
cette phase : chaque changement voulu du DXF est prouvé par le banc de mesure et par des tests.
Règle tests d'abord habituelle (3 preuves).

Étape 0 — Correctif du dessin à l'envers : s'il n'est pas déjà fait (prompt
docs/phases/correctif_dxf_miroir.md), fais-le d'abord.

Étape 1 — Banc de mesure (outils/mesure_plans.py + tests) : compare un DXF produit à mon DXF de
référence, bande par bande.
- Calage : les deux dessins n'ont pas la même échelle ni la même origine. Calage par
  transformation de similitude (échelle, rotation, translation), trouvée automatiquement si tu peux
  (par exemple sur les textes ou les coins du rectangle de la station), sinon à partir de 3 paires
  de points enregistrées une fois dans un petit fichier de calage à côté de la référence.
- Scores : nombre d'entités par type et par calque ; textes retrouvés (même texte normalisé, à moins
  de N mm après calage), en % du total et à part pour les « PM » ; longueur de trait de référence
  couverte par l'appli (à moins de 1 mm à l'échelle papier), en % ; cercles et blocs retrouvés,
  en % ; entités en trop (parasites).
- Sortie : un tableau lisible dans la console et un fichier JSON daté dans le dossier de mesures
  (hors git), pour suivre la progression d'une version à l'autre.
- Donne le score de départ sur les plans 001 et 002.

Étape 2 — Mise en dossier automatique, depuis un gabarit :
- Gabarit : un DXF que je choisis une fois (Réglages > Plans, gardé dans mon dossier personnel,
  jamais dans le dépôt). On en importe les blocs (CadreA3-h, cartouches, Historique_transpole,
  Liste_Folio, TITREFOLIO, blocs de symboles) et les calques.
- Écran Plans → DXF : une carte « Dossier » avec les champs saisis une fois (titre, référence
  principale et secondaire, édition, date, dessinateur, échelle), préremplis depuis le dernier
  dossier.
- Le DXF produit contient : PGDG (cartouche et historique remplis, nombre de folios), 001 (liste
  des folios générée), un folio A3 par plan (fenêtre cadrée sur le plan à l'échelle choisie,
  cartouche rempli, numéro de folio), et la vue d'ensemble s'il y a plusieurs plans (pour
  l'instant, plans posés l'un après l'autre ; le raccord précis viendra plus tard).
- Tests : le DXF passe l'audit ezdxf ; présentations, fenêtres et attributs présents et remplis.
  Je vérifierai l'ouverture dans AutoCAD.

Étape 3 — Textes (la plus grosse part de mon travail) :
- Les petits éléments aujourd'hui écartés comme « texte » sont regroupés en mots et lignes de texte,
  avec leur angle (rectangle orienté), lus par Tesseract sur l'image redressée, et posés en MTEXT sur
  le calque TEXTE, à la bonne place, à la bonne hauteur et au bon angle. Ils ne sont plus vectorisés
  en petits traits.
- Aide à la lecture par motifs connus (« PM 805 », « PM 823.9974 », « PR 25.11 », numéros à 3 chiffres,
  « 4x2.5 K25 », « 105-BT-PC-57-204 », « 10 PL »…), réglables comme le lexique des tableaux.
- Chaque texte garde sa confiance ; les textes douteux sont listés dans un fichier
  <plan>_textes_a_relire.json, pour la future relecture de plan.
- Score : textes retrouvés (dont les PM) sur 001 et 002, avant et après. Montre aussi 10 exemples
  d'erreurs de lecture, pour qu'on voie ce qui reste dur.

Étapes suivantes, à planifier seulement (pas de code avant mon accord) :
4. Symboles → blocs nommés de ma bibliothèque, reconnus en prenant la légende du plan comme
   modèle, posés sur le calque Eclairage avec leur angle.
5. Formes : lignes droites en LINE, cercles et arcs en CIRCLE / ARC, traits épais en une polyligne
   épaisse, pleins noirs en HATCH, pointillés avec leur type de ligne, SPLINE gardée seulement pour
   les vraies courbes ; calques d'entreprise.
6. Relecture de plan dans l'appli : le DXF par-dessus le scan, liste des textes et symboles douteux,
   valider ou corriger, puis enregistrement dans une copie du DXF.
7. Raccord de plusieurs scans pour la vue d'ensemble.

Règles habituelles : branche interface-qt (ou une branche plans-qualite partie d'elle) poussée en
sauvegarde, jamais main ; tests verts et flake8 propre avant chaque commit ; mêmes Excel ; clé API et
données client hors du dépôt ; ne lis pas cle_privee_ed25519.bin ni TriosSeconverter_prive ; essais
uniquement sur des copies ; captures prises depuis la fenêtre principale. Plan d'abord, puis
l'étape 0 ou 1, et rapport.

---

## Addendum (2026-12-11) — fichiers de référence + étape 0-bis

Fichiers de référence copiés dans references/plans_valides/P1B-C-204-037/ (jamais commités) :
P1B-C-204-037-001.tif, P1B-C-204-037-002.tif, P1B.C.PRE.ECL.204.037.dxf. Source :
C:\Users\Triomphe Tchounda\Downloads\document listing opidis\ (scans dans doc_a_traiter\…\OneDrive_1_04-08-2026\,
DXF final dans DOC FINAL\plans 2D DWG\TACHE30_LOT47\).

Étape 0-bis (AVANT l'étape 0) — vitesse de la séparation texte/traits (98 % du temps) :
- cad/raster_tif_extractor.py::_separate_text_geometry boucle sur chaque composante (~2 600 sur un
  A0 à 200 DPI) et, à chaque tour, compare toute l'image (labels == lbl) puis fait un bitwise_or
  pleine image. Coût proportionnel à (nombre de composantes × taille de l'image). Même boucle dans
  le chemin de secours de cad/vectorizer.py (vers les lignes 828-837).
- Remplacer par un tri vectorisé : un tableau booléen par étiquette, calculé depuis stats
  (max(largeur, hauteur) < seuil, fond exclu), puis une indexation labels → masque en une seule
  passe. Méthode mesurée sur P1B-C-204-037-001.tif : 1,1 s au lieu d'environ 6 min, masques
  identiques au pixel près.
- [test] Masques identiques au pixel près à l'ancienne fonction (gardée comme référence) sur une
  image fabriquée avec des composantes de tailles variées, y compris exactement au seuil. DXF
  identique (même signature que main) sur un TIF fabriqué. Mutation : seuil décalé d'un pixel → rouge.
- Donner la nouvelle durée de chaque étape sur la copie de 00169325.tif et sur P1B-C-204-037-001.tif.

Observations du DXF de référence (pour le banc, étape 1) : modelspace en 3 bandes (001 en haut avec
176 PM ; 002 au milieu ; vue d'ensemble en bas) ; présentations 001/002/003/004/PGDG ; 767 MTEXT,
677 LINE, 361 SPLINE, 332 CIRCLE, 312 LWPOLYLINE, 60 HATCH, 40 INSERT (EP, J, Liste_Folio,
TITREFOLIO), 21 ARC ; la plupart des entités sur le calque 0.

## Correction de méthode — calage du banc (2026-12-11, après étape 0 validée)

Méthode « coins du cadre / enveloppe » REFUSÉE : le DXF produit porte le bord de la feuille scannée,
le cartouche d'origine et la légende, alors que la bande de référence ne contient que le dessin du
tunnel (mes cadres A3 et cartouches sont dans les présentations). Coins et enveloppe ne se
correspondent donc pas, et le calage serait faux sans que ça se voie. Méthode retenue pour l'étape 1 :
1. Caler la RÉFÉRENCE sur le SCAN, pas sur le DXF produit. Le DXF produit est déjà dans le repère du
   scan (pixel × scale, y inversé) → d'où le lien produit ↔ référence.
2. Calage automatique : rastériser la bande de référence, puis chercher la similitude (échelle,
   rotation, translation, SANS réflexion) qui la superpose au scan — points caractéristiques
   (ORB/AKAZE) + RANSAC, puis affinage (ECC, ou ICP sur les traits). Échelle initialisée sur les
   textes PM présents des deux côtés si possible.
3. Qualité du calage TOUJOURS rapportée : résidu RMS en mm (échelle papier) et % des traits de la
   référence qui tombent sur de l'encre du scan à moins de 1 mm. Sous 80 % ou réflexion détectée →
   le banc REFUSE de donner des scores et le dit clairement.
4. Repli : calage.json (3 paires de points référence ↔ scan) à côté de la référence, prioritaire.
5. Preuve visuelle à chaque calcul : un PNG de la bande de référence calée, dessinée en couleur
   par-dessus le scan, joint à chaque rapport de mesure.
6. Bandes : 001 en haut, 002 au milieu, vue d'ensemble en bas (non comparée pour l'instant).
Reste validé : scores par bande, JSON daté dans mesures/, ~0 % attendu au départ pour textes,
cercles et blocs.
