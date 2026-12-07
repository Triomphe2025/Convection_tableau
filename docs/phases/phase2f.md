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
