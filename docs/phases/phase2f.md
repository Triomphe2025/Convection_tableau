Enregistre d'abord ce prompt mot pour mot dans docs/phases/phase2f.md (committé sur la branche) et relis-le avant chaque commit.

Préambule (fin de la 2E) :
a. [test] Liste de l'écran Types : ta capture cote_4a_types.png montre encore du blanc autour des
   cartes et en bas de la liste, et le titre « TABLEAUX → EXCEL » rogné en haut. Thème à appliquer
   aussi à la zone intérieure de la liste (viewport et widget de contenu), pas seulement au cadre.
   Renforce test_qt_fonds_sombres : il passe malgré ce blanc, sans doute parce qu'il fait une
   moyenne et que les cartes sombres la font baisser. Il doit compter les pixels très clairs et
   échouer au-delà de 2 % de la surface d'un widget. Rouge d'abord sur la liste des Types, puis
   vert.
b. Réglages : ajoute le sous-texte gris sous les interrupteurs, comme 05_reglages.png
   (« 50 % moins cher, résultat différé. », « Ignore le cache. Utile après un changement de
   modèle. »).
Les autres petits écarts que tu as listés (singulier, 2e ligne, carré, œil) : on les laisse.

Contexte : nouvelle interface PySide6, branche interface-qt. Écrans d'après
docs/maquettes/08_traitement_plan_a_debut.png et 08_traitement_plan_b_fin.png pour les plans.

Mise en forme Excel : deux cartes séparées, « Mettre en forme un Excel » et « Reprendre les
espacements du PDF », chacune avec ses champs et son bouton, toujours visibles ; mêmes fonctions
que _start_format et _start_spacing_update de l'interface actuelle (et le même code que l'outil
« Mettre en forme » de l'écran Terminé, sans le dupliquer). Travail dans un fil, avancement et
résultat à l'écran, bouton Ouvrir le fichier produit. Jamais d'écriture sur le fichier d'origine
sans copie : si l'interface actuelle écrase la source, propose « Enregistrer sous » avec un nom
par défaut, et dis-le-moi dans le rapport.

Plans -> DXF : file de plans ; finesse en trois niveaux (Rapide / Standard / Précis) qui
remplacent « nombre de points » et « seuil texte » (ces valeurs restent réglables en Mode
expert) ; écran d'attente « Vectorisation en direct » : le pipeline DXF émet des événements par
étape (nettoyage, textes et traits, squelette, vecteurs, export) et, pendant l'étape vecteurs,
des paquets d'entités tracées que la vue dessine au fur et à mesure par-dessus le scan ;
compteurs par calque ; série de plans case par case ; à la fin, superposition DXF / scan avec
un curseur d'opacité. Pause / Arrêter comme pour les tableaux ; l'interface reste fluide (tout
le calcul dans un fil, la vue dessine par paquets).
Si le pipeline ne peut pas émettre d'entités partielles sans refonte, dis-le-moi et affiche
seulement les étapes et les compteurs.

Tests (tests d'abord, 3 preuves, par l'écran quand c'est l'écran qui est en jeu) :
- mêmes fichiers qu'avec l'interface actuelle pour les mêmes réglages : Excel mis en forme
  comparé cellule par cellule (valeurs et mise en forme), DXF comparé par nombre d'entités par
  calque et par type, et par coordonnées arrondies ;
- chaque niveau de finesse donne exactement les mêmes valeurs internes que les réglages
  manuels correspondants ;
- le fichier d'origine n'est jamais modifié ;
- un faux pipeline qui émet des événements : étapes, compteurs et paquets dessinés à l'écran.
Fichiers d'essai : petits extraits fabriqués pour les tests. Mes plans réels (par exemple
00169325.tif) peuvent servir à l'essai réel, sur une copie, jamais commités.

Captures : chaque écran côte à côte avec sa maquette (captures/, non commité), et regarde-les :
liste honnête des différences qui restent.

Règles (valables à chaque étape) :
- branche dédiée, jamais de travail direct sur main ;
- interface.py et l'exe actuel restent inchangés ; le nouveau code va dans trios_qt/ ;
- avant chaque commit : suite de tests complète verte et flake8 propre sur les fichiers touchés ;
- tu peux pousser la branche interface-qt en sauvegarde après chaque étape ; jamais main sans mon
  accord ; jamais de git push --force ; jamais de git reset --hard sans me demander ;
- la clé API ne va jamais dans un fichier commité ; references/excels_valides/ reste hors de git ;
  aucune donnée client dans le dépôt ;
- ne lis pas cle_privee_ed25519.bin et ne touche pas au dossier TriosSeconverter_prive ;
  l'obfuscation ne modifie jamais les sources ;
- la conversion doit produire exactement les mêmes Excel et les mêmes DXF ; essais uniquement
  sur des copies ;
- commence par me montrer ton plan ; avance par petites étapes, un commit par étape ; termine
  par un rapport : fichiers touchés, tests ajoutés avec leurs 3 sorties, résultat de la suite,
  vérifications à faire à la main, et les captures côte à côte.

---

## Retouches 2F

Enregistre d'abord ce prompt mot pour mot à la fin de docs/phases/phase2f.md (section « Retouches 2F »), puis exécute-le.

Contexte : vérification dans la VRAIE fenêtre (FenetrePrincipale, clic sur la barre latérale).
« Mise en forme Excel » et « Plans → DXF » affichent une page vide avec seulement le titre :
fenetre.py n'instancie ni PageMiseEnForme, ni PagePlans, ni PageAttentePlan, et
PagePlans.lancer_demande n'est connecté à rien. Tes captures montraient ces écrans ouverts
seuls, hors de la fenêtre. Règle tests d'abord habituelle (3 preuves).

Règle permanente à ajouter à CLAUDE.md (section Tests d'abord) : « Les captures d'écran et les
tests d'écran passent par la fenêtre principale, en naviguant comme un utilisateur (clic sur la
barre latérale, boutons). Une capture d'un widget ouvert seul ne compte pas comme preuve. »

1. [test] Garde-fou permanent : pour chaque entrée de la barre latérale, cliquer dessus dans
   FenetrePrincipale et vérifier que la page affichée est le bon écran (par sa classe) et
   qu'elle contient ses éléments principaux (pas seulement un titre). Rouge aujourd'hui sur
   Mise en forme et Plans.
2. [test] Monter PageMiseEnForme et PagePlans dans la fenêtre ; « Lancer » démarre ServicePlans,
   affiche PageAttentePlan et lui relaie les événements par le même pont Qt (QueuedConnection)
   que les tableaux. Arrêter, Mini-fenêtre et la fin (bouton Ouvrir le DXF, Dossier) marchent
   depuis la fenêtre. Test par la fenêtre, avec le faux pipeline.
3. [test] Superposition alignée : aujourd'hui, le scan est posé en pixels et les entités arrivent
   en mm (pixels × scale), avec y inversé dans _tracer. Le tracé est donc environ 8 fois trop
   petit et retourné par rapport au scan. Convertis les entités dans le repère de l'image affichée
   (diviser par scale, et le bon sens de y). Test avec le VRAI pipeline sur un petit TIF fabriqué
   (un rectangle et un cercle à des positions connues) : le rectangle englobant du tracé
   recouvre celui du dessin sur le scan à quelques pixels près.
4. Scan derrière le tracé aussi pour un plan PDF : rends la page avec fitz, à la même résolution
   que celle utilisée par le pipeline, pour que l'alignement du point 3 tienne aussi.
5. Arrêter : le pipeline n'est pas interruptible au milieu d'un plan. Le bouton le dit
   (« Arrêt après ce plan ») et l'écran affiche « Arrêt demandé… » jusqu'à la fin du plan en cours.
6. Essai réel (non commité) : une copie de 00169325.tif dans un dossier isolé, lancée DEPUIS LA
   FENÊTRE. Captures en cours de vectorisation et à la fin, curseur d'opacité à 50 %. Le tracé
   doit recouvrir le scan. Donne aussi la durée et dis si l'interface est restée fluide.

Captures côte à côte avec 08_a et 08_b, prises depuis la fenêtre, et liste honnête des écarts.

Règles habituelles (branche interface-qt poussée en sauvegarde, jamais main ; tests verts et
flake8 propre avant chaque commit ; mêmes Excel et mêmes DXF ; clé API et données client hors du
dépôt ; ne lis pas cle_privee_ed25519.bin ni TriosSeconverter_prive ; essais uniquement sur des
copies). Plan d'abord, rapport à la fin.

---

## Retouches 2F-bis

Enregistre d'abord ce prompt mot pour mot à la fin de docs/phases/phase2f.md (section « Retouches 2F-bis »), puis exécute-le.

Vérifié sur tes captures R6 : l'alignement de fin est bon, merci. Il reste l'attente elle-même.
Règle tests d'abord habituelle (3 preuves), tests et captures par la fenêtre.

1. [test] Cadrage : aujourd'hui fitInView n'est appelé que dans _entites, donc pendant les ~13 min
   avant l'étape Vecteurs, la vue montre un morceau agrandi du scan (une seule ligne visible,
   barres de défilement). Cadre la vue sur le scan dès qu'il est posé, à chaque redimensionnement
   et à chaque paquet d'entités. Masque les barres de défilement. Test par la fenêtre : après
   plan_debut, tout le scan est visible dans la vue.
2. [test] Aperçus réels des étapes : ajoute au pipeline un rappel facultatif on_apercu(etape,
   image) (par défaut None, DXF strictement identique), appelé à la fin de Nettoyage (image
   nettoyée), de Textes et traits (zones de texte détectées, à dessiner en couleur par-dessus) et de
   Squelette (squelette du dessin). L'écran les superpose au scan au fur et à mesure, chaque
   couche dans sa couleur, dans le même repère que le tracé. Images réduites avant l'envoi
   (même plafond que l'aperçu) pour ne pas ralentir. Ajoute aussi un chronomètre par étape
   (temps écoulé de l'étape en cours, durée des étapes finies).
   Donne-moi d'abord la durée de chaque étape sur 00169325.tif, pour savoir où passent les 14 min.
3. Scan affiché en négatif (traits clairs sur fond sombre, comme 08_a), curseur d'opacité inchangé.
4. [test] Non-régression PDF : R4 a fait passer le pipeline par dpi_rendu_pdf (vectorizer.py
   ligne 621). Prouve que le DXF d'un PDF raster est identique à celui de main (entités par calque
   et par type, coordonnées arrondies), sur un petit PDF raster fabriqué et sur un vrai plan PDF
   en copie si tu en as un.
5. Durée : même plan (copie de 00169325.tif), même finesse. Compare le temps du pipeline appelé
   seul (sans rappels, comme l'ancienne interface) et lancé depuis la nouvelle fenêtre. L'écart
   doit rester sous 5 %. Sinon, dis-moi d'où il vient avant de corriger.
6. Si c'est rapide : pastilles d'en-tête (« Plan scanné · vectorisation », « Sur ce PC · gratuit »,
   « → DXF AutoCAD »), badge « DXF écrit » sur la vue à la fin, icône dans les cartes de la série.

Captures depuis la fenêtre : début, milieu (après Squelette) et fin, côte à côte avec 08_a/08_b.
Règles habituelles (branche interface-qt poussée en sauvegarde, jamais main ; tests verts et
flake8 propre avant chaque commit ; mêmes Excel et mêmes DXF ; clé API et données client hors du
dépôt ; ne lis pas cle_privee_ed25519.bin ni TriosSeconverter_prive ; essais uniquement sur des
copies). Plan d'abord, rapport à la fin.
