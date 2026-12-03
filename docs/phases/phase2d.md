Contexte : nouvelle interface PySide6, branche interface-qt. Écrans d'après
docs/maquettes/03_termine.png et 04_relecture.png. Les points viennent de <nom>_points.json
(phase 1B).

Préambule — 3 finitions de l'écran lot (09_attente_lot.png), vérifiées par capture :
a. Lot rapatrié : la pastille verte roule sur la piste « retour » en haut, l'étiquette
   « retour des résultats » est à droite de cette piste (comme la maquette), et la taille
   « xx Mo » ne touche plus la pastille.
b. Anneau « pages lues » : « sur 116 » en petit (taille du libellé secondaire de la maquette),
   le nombre seul en grand.
c. Carte « Pendant ce temps » : lignes à la taille de texte normale, chacune sur un léger fond
   de ligne comme la maquette.

Écran Terminé : chiffres clés (tableaux, pages par nature, points à relire, coût et durée,
pages servies par le cache) ; « Ce qui demande ton attention » (pages signalées, cellules qui
s'écartent, résultat du contrôle Claude / Tesseract) ; bouton principal « Relire les N points » ;
Ouvrir l'Excel, Dossier ; outils d'après (auditer, comparer au scan, enrichir le lexique,
mettre en forme) qui appellent le code existant.
Branchements : le bouton « Voir le résumé » de l'écran Traitement ouvre Terminé ; le lien
« Relire » de la carte « Pendant ce temps » (écran lot) ouvre Relecture sur ce document ; le
compteur de Relecture dans la barre latérale = nombre de points encore « À voir ».

Écran Relecture :
- liste des points (QListView) avec leur état : À voir, Gardé, Corrigé, Passé ; compteur et
  barre « n sur N traités » ;
- au centre, l'extrait du scan zoomé sur la cellule (QGraphicsView, image de la page du dossier
  de travail, cadre orange sur la cellule, cadre bleu pointillé sur la ligne de comparaison),
  miniature de la page avec la zone, zoom - / + ; si l'image de la page n'existe plus dans le
  dossier de travail, la régénérer depuis le PDF (sans bloquer l'interface) ou afficher un
  message clair, jamais un écran vide ;
- la ligne en champs modifiables, la cellule douteuse en orange, l'explication et la confiance ;
- Garder (Entrée), Remplacer par la suggestion (R), Passer (Échap), Tab = cellule suivante,
  Ctrl+flèche bas = point suivant ; case « Retenir dans le lexique » (code du lexique existant) ;
- « Enregistrer dans l'Excel » : écrit les valeurs corrigées dans le classeur (openpyxl, mise en
  forme conservée), retire l'orange des points traités, ajoute un commentaire « Relu le <date> »,
  et garde la première fois une copie <nom>_avant_relecture.xlsx. Si l'Excel est ouvert dans
  Excel (fichier verrouillé), le dire clairement et ne rien perdre de la relecture en cours.
- l'état de la relecture (points traités) est conservé si on ferme l'appli et qu'on revient.
Le mode « page par page pendant la conversion » réutilise ce même écran.

Tests (tests d'abord, 3 preuves par test comme d'habitude) : un classeur et un points.json de
test (fabriqués pour le test, aucune donnée client) ; garder / remplacer / passer modifient le
classeur comme prévu ; la mise en forme des autres cellules est intacte ; la copie de
sauvegarde existe et n'est créée qu'une fois ; les raccourcis clavier marchent ; classeur
verrouillé = message, pas de plantage ; état de relecture retrouvé après redémarrage.
Essai réel en plus (sans le committer) : ouvre la Relecture sur un vrai couple Excel +
points.json déjà produit (par exemple PE142 ou PE143) sur une COPIE du classeur, et
joins la capture au rapport.

Captures : pour chaque écran, une image côte à côte maquette / rendu (dans captures/, non
commité), comme pour la 2C.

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
- la conversion produit toujours les mêmes Excel ; seule la relecture, sur mon action, modifie
  un classeur (avec sa copie de sauvegarde) ; ne modifie jamais un de mes originaux pendant tes
  essais, travaille sur des copies ;
- commence par me montrer ton plan ; avance par petites étapes, un commit par étape ; termine
  par un rapport : fichiers touchés, tests ajoutés, résultat de la suite, vérifications à
  faire à la main, et les captures côte à côte.

## Retouches 2D

Contexte : vérification de la 2D (0aae76d, 6c44495) en jouant l'écran comme un utilisateur, sur un
classeur et un points.json factices. Plusieurs défauts passent à travers les tests actuels parce
qu'ils testent relecture_modele et pas l'écran. Règle tests d'abord habituelle (3 preuves).
Chaque test ci-dessous passe PAR L'ÉCRAN (pytest-qt : on tape dans les champs, on appuie sur les
touches) puis relit le classeur avec openpyxl.

A. Bugs à corriger en premier
1. [test] Valeur tapée à la main : si l'utilisateur modifie le champ de la cellule douteuse puis
   valide (Entrée ou bouton), le point devient « Corrigé » avec la valeur TAPÉE, et c'est elle qui
   est écrite dans l'Excel. Toute autre cellule de la ligne modifiée à la main est écrite aussi.
   Aujourd'hui la saisie est ignorée et la valeur fausse est marquée relue.
   Test : taper « X », Entrée, Enregistrer → la cellule vaut « X ».
2. [test] Garde-fou d'écriture : avant d'écrire une cellule, vérifier qu'elle contient encore la
   valeur d'origine du point (champ valeur). Sinon (lignes insérées, Excel retouché à la main),
   ne rien écrire pour ce point, le laisser « À voir » et le signaler à l'écran.
3. [test] Commentaire : ne jamais effacer le commentaire existant ; ajouter à la suite
   « Relu le <date> — gardé » ou « Relu le <date> — corrigé, lu à l'origine : <ancienne valeur> »
   (comme generer_classeur qui ajoute à l'ancien commentaire).
4. [test] Fond : à l'enregistrement, la cellule traitée reprend le fond des cellules normales de
   sa ligne, pas forcément « aucun fond ».
5. [test] « Remplacer par la suggestion » (et R) n'existe que s'il y a une suggestion : bouton
   caché et touche R sans effet sinon. Les boutons affichent la valeur, comme la maquette :
   « Garder « … » Entrée », « Remplacer par « … » R ».
6. [test] Image du scan dans l'appli réelle : fenetre.ouvrir_relecture doit fournir les images.
   On prend l'image de la page dans le dossier de travail ; si elle n'y est plus, on la régénère
   depuis le PDF (regenerer_image_page) dans un fil de travail, avec un indicateur « chargement »,
   puis on la garde en cache. Si le chemin du PDF source manque dans le points.json, ajoute-le
   à l'enveloppe à l'écriture (ça ne change pas l'Excel ; le filet « mêmes cellules » doit rester
   vert). Test : ouvrir la Relecture via la fenêtre (pas en passant l'image à la main) → l'image
   est affichée.
7. [test] Terminé avec les vrais chiffres : tableaux, pages par nature, durée, coût, pages servies
   par le cache. Ces chiffres viennent de la fin de conversion et sont aussi enregistrés dans
   l'enveloppe du points.json (« resume »), pour qu'ils s'affichent encore si on rouvre plus tard.
   Test : FIN → Voir le résumé → aucune carte à 0 quand les données existent.
8. [test] Lexique : « Retenir dans le lexique » appelle le code existant d'ajout au lexique
   (celui d'« Ajouter au lexique » de l'ancienne interface) avec la colonne, la valeur lue et la
   valeur retenue, sur Garder comme sur Corriger.
9. [test] Compteur de la barre latérale = points de cellule encore « À voir » (les mêmes que la
   liste), mis à jour dès la fin de conversion, pas seulement à l'ouverture de la Relecture.
10. Relecture ouverte sans document en cours : bouton « Ouvrir un document à relire » (choisir un
   _points.json ou l'Excel à côté duquel il se trouve) au lieu d'un écran vide.

B. Visuel (04_relecture.png), vérifié par capture côte à côte
- Extrait zoomé sur la cellule à l'ouverture (environ 8 lignes visibles, centré sur la zone) avec
  le cadre orange ; cadre bleu pointillé sur la ligne de comparaison quand le point en a une
  (écart avec une ligne voisine) ; miniature de la page entière à gauche avec la zone ; légende
  « cellule douteuse / ligne de comparaison » dessous. Sans zone connue : page entière et la
  mention « position de la cellule inconnue ».
- Explication dans l'encadré orange avec icône, comme la maquette.
- Liste des points : pastille orange, texte non tronqué, état en couleur.

C. Outils « Ensuite » de l'écran Terminé : branche les 4 sur le code existant (auditer le
classeur, comparer au scan, enrichir le lexique, mettre en forme). Travail lourd dans un fil,
résultat affiché à l'écran, jamais d'écriture sur un original sans copie.

Règles habituelles (branche interface-qt poussée en sauvegarde, jamais main ; tests verts et
flake8 propre avant chaque commit ; mêmes Excel à la conversion ; clé API et données client hors
du dépôt ; ne lis pas cle_privee_ed25519.bin ni TriosSeconverter_prive ; essais uniquement sur des
copies). Plan d'abord, puis rapport : tests avec leurs 3 sorties, captures côte à côte, et pour
le point A1 le contenu de la cellule et de son commentaire avant et après.

## Retouches 2D-bis

Contexte : vérification par l'écran (fenêtre réelle, ouvrir_relecture, champs tapés, enregistrer
puis relecture du classeur avec openpyxl) sur un classeur et un points.json factices. Emplacement
du lexique (A8) validé, zoom validé. Règle tests d'abord habituelle (3 preuves), tests par l'écran.

1. [test] BUG GRAVE — deux points sur la même ligne (ex. C5 et D5) : taper une valeur dans C5,
   valider, puis Garder D5, puis UN SEUL Enregistrer → aujourd'hui C5 revient à l'ancienne valeur
   fausse, sans orange, avec le commentaire « corrigé ». Cause : la décision sur D5 réécrit toute
   la ligne avec les valeurs affichées avant la correction de C5.
   À faire : n'écrire, pour un point, que les cellules que l'utilisateur a réellement modifiées
   dans CE point (comparées à la valeur affichée à l'ouverture du point), et ne jamais écrire
   une cellule qui appartient à un autre point (c'est la décision de cet autre point qui compte).
   Quand on affiche la ligne d'un point, montrer pour les cellules des autres points déjà décidés
   leur valeur retenue, pas l'ancienne.
   Tests : ce scénario exact, puis le même dans l'autre ordre (D5 d'abord), puis avec une
   correction tapée sur les deux cellules.
2. [test] Enregistrer plusieurs fois : un point déjà écrit dans l'Excel est marqué (par exemple
   « ecrit_le ») et n'est plus retraité aux enregistrements suivants : pas de deuxième ligne
   « Relu le… » dans le commentaire, et le garde-fou ne le repasse pas en « À voir ». Le garde-fou
   ne s'applique qu'aux points pas encore écrits. Si l'utilisateur rechange la décision d'un point
   déjà écrit, il est réécrit une fois, avec une nouvelle ligne de commentaire.
   Test : taper C5 → Enregistrer → Garder D5 → Enregistrer → Enregistrer : C5 garde la valeur
   tapée et reste « Corrigé », D5 « Gardé », une seule ligne « Relu le… » par cellule.
3. [test] Mise en page : à la taille 1360 x 880, avec des valeurs de 40 caractères, rien ne sort
   de la fenêtre (le bouton Enregistrer, le zoom et la case « Retenir dans le lexique » restent
   visibles). Libellés des boutons raccourcis avec « … » au-delà d'environ 20 caractères, valeur
   complète en infobulle. Liste des points : texte non tronqué (retour à la ligne) et pastille
   orange comme la maquette.

Règles habituelles (branche interface-qt poussée en sauvegarde, jamais main ; tests verts et
flake8 propre avant chaque commit ; mêmes Excel à la conversion ; clé API et données client hors
du dépôt ; ne lis pas cle_privee_ed25519.bin ni TriosSeconverter_prive ; essais uniquement sur des
copies). Plan d'abord. Rapport : tests avec leurs 3 sorties, et pour les points 1 et 2 le contenu
de C5 et D5 (valeur, fond, commentaire) après chaque enregistrement.
