Enregistre d'abord ce prompt mot pour mot dans docs/phases/phase2e.md (committé sur la branche) et relis-le avant chaque commit.

Préambule (fin de la 2D) :
a. Donne-moi le total final de la suite complète de la 2D-bis. Le test de budget temps qui échoue
   quand la machine est chargée : rends-le stable (marge ou marqueur « lent ») sans l'affaiblir,
   et explique ce que tu as changé.
b. [test] Largeur de l'écran Relecture : aujourd'hui, l'ouvrir élargit la fenêtre à 1409 px
   minimum. La ligne d'aide des raccourcis doit passer à la ligne, le titre doit être abrégé avec
   « … » (nom complet en infobulle) et les champs doivent pouvoir rétrécir. Test : avec un nom de
   fichier de 60 caractères et des valeurs de 40, fenetre.minimumSizeHint().width() <= 1280, et
   la fenêtre garde la taille 1360 x 880 quand on ouvre la Relecture.

Contexte : nouvelle interface PySide6, branche interface-qt. Écrans d'après
docs/maquettes/05_reglages.png et 06_types.png. Le registre vient de la phase 1B. Ce qui existe
déjà : trios_qt/reglages.py (clé API chiffrée DPAPI dans QSettings, tests avec QSettings isolés).
Réutilise-le, ne crée pas un deuxième stockage.

Réglages : profil de lecture par défaut, mode lot par défaut, relire même les pages en cache,
cache (taille, vider avec confirmation), clé API masquée avec Afficher et Tester. Tester fait un
vrai appel minimal à l'API, dans un fil, avec un message clair (valide / refusée / pas de réseau),
et la clé n'apparaît jamais dans un journal. Lexique : ajouter un Excel corrigé (code existant
ajouter_au_lexique), consulter, et voir les formes retenues depuis la Relecture (feuille
« Retenues » de lexique_utilisateur.xlsx). Lien vers Types de documents. Mode expert qui affiche
les moteurs expérimentaux (Docling, Ollama, Hybride, Agent) et les outils de diagnostic. Pour
l'instant, un bouton « Ouvrir l'interface classique » suffit pour les journaux Ollama,
l'observateur API et le test Ollama.
Chaque réglage doit vraiment agir : le profil et le mode lot par défaut préremplissent l'écran
Convertir ; « relire même en cache » est transmis au service.

Types de documents : liste par famille (Tableaux -> Excel, Plans -> DXF, Mixtes, Classeurs et
journaux), détail du type choisi (reconnaissance, colonnes et largeurs, champs du pied, sorties,
lecture par défaut, écran d'attente, relecture), « Tester sur un fichier » (detecter_type et ses
preuves), Dupliquer, Modifier (éditeur qui remplace TemplateEditorDialog : colonnes, largeurs,
champs du pied, mots de reconnaissance). Les modifications restent lisibles par l'ancien
TemplateManager.
À trancher dans ton plan, avant de coder : où sont écrites les modifications de types dans
l'exe ? templates.json est embarqué dans le dossier de l'exe, donc une mise à jour de l'exe
l'écraserait. Propose une solution (par exemple les types de l'utilisateur dans son dossier
personnel, fusionnés au chargement, l'ancien TemplateManager les voyant aussi) et attends mon
accord. Avant la première écriture, garde une copie de sauvegarde du fichier modifié.

Tests (tests d'abord, 3 preuves, par l'écran quand c'est l'écran qui est en jeu) : aller-retour
templates.json (lecture, modification à l'écran, relecture par TemplateManager) ; réglages
conservés après redémarrage (QSettings isolés) ; un réglage modifié change bien l'écran Convertir ;
Tester la clé avec un faux client (valide / refusée / pas de réseau) ; la clé n'apparaît dans
aucun fichier ni journal.

Captures : chaque écran côte à côte avec sa maquette (captures/, non commité).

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
- la conversion doit produire exactement les mêmes Excel ; essais uniquement sur des copies ;
- commence par me montrer ton plan ; avance par petites étapes, un commit par étape ; termine
  par un rapport : fichiers touchés, tests ajoutés avec leurs 3 sorties, résultat de la suite,
  vérifications à faire à la main, et les captures côte à côte.

## Retouches 2E

Contexte : vérification par l'écran (fenêtre réelle, QSettings et MODELES_UTILISATEUR isolés).
Ce qui marche : copie d'un type livré, aller-retour des champs, type relu après redémarrage, type
livré intact, détection qui voit le type utilisateur. Interrupteurs validés. L'assistant « page
exemple » reste un squelette : ce sera la phase 2G. Règle tests d'abord habituelle (3 preuves).

A. Fonctionnement
1. [test] Renommer un type utilisateur dans l'éditeur (nom différent de nom_origine) : l'ancien
   nom disparaît, sans doublon. Aujourd'hui, « Bornier Keolis » renommé en « Bornier Keolis v2 »
   laisse les deux dans le fichier utilisateur. Test par l'écran : modifier → renommer →
   enregistrer → nouveau TemplateManager → un seul des deux noms.
2. [test] Bouton « Supprimer » sur un type utilisateur seulement (absent ou désactivé sur un type
   livré), avec une confirmation qui nomme le type, une copie .bak avant d'écrire, et un message
   clair si l'écriture échoue.
3. [test] Vérification après enregistrement : relire le contenu (colonnes, largeurs, mots de
   reconnaissance, champs du pied), pas seulement le nom. Aujourd'hui, si on modifie un type qui
   existe déjà et que l'écriture échoue, l'ancienne version est relue et l'écran annonce
   « Type enregistré ».

B. Visuel : ta propre capture cote_4a_types.png montre l'écart ; regarde chaque capture et liste
   toutes les différences avec la maquette, pas seulement celles que tu as corrigées.
4. [test] Garde-fou contre les zones blanches, puisque le problème revient (barre latérale en 2A,
   listes ici) : un test pytest-qt qui ouvre chaque écran de la fenêtre, parcourt les widgets
   visibles (listes, zones défilantes, listes déroulantes, champs, boutons), en fait une capture
   et échoue si l'un d'eux a un fond clair (luminance moyenne au-dessus d'un seuil) alors que le
   thème est sombre. Il doit être rouge aujourd'hui sur Types et Réglages.
5. Écran Types (06_types.png) :
   - liste de gauche thémée : titres de famille en couleur (TABLEAUX → EXCEL, PLANS → DXF,
     MIXTES, CLASSEURS ET JOURNAUX), une carte par type (nom + colonnes), le type choisi encadré
     en rose ;
   - « Nouveau type » en bouton rose principal ;
   - détail : famille en petit rose, nom du type en grand, deux encadrés « Comment il est
     reconnu » (puces cochées) et « Ce qui est produit » (puces flèches), colonnes et champs du
     pied en étiquettes avec la largeur, ligne du bas (lecture par défaut, écran d'attente,
     relecture) ;
   - bandeau assistant avec les 5 étapes dans des cases et « Commencer » en lien rose ;
   - dans la barre latérale, « Réglages » reste en surbrillance sur l'écran Types (ta capture
     montre « Convertir »).
6. Écran Réglages (05_reglages.png) : liste du profil et champ de la clé thémés et lisibles ;
   bouton œil pour Afficher ; lien « Obtenir ou gérer une clé » en rose ; état de la clé en
   couleur (vert « Clé valide · enregistrée sur ce PC uniquement », orange si absente, rouge si
   refusée) ; interrupteurs stylés pour Mode économique, Relire même les pages déjà lues et
   Mode expert, avec leur sous-texte gris.

Règles habituelles (branche interface-qt poussée en sauvegarde, jamais main ; tests verts et
flake8 propre avant chaque commit ; mêmes Excel à la conversion ; clé API et données client hors
du dépôt ; ne lis pas cle_privee_ed25519.bin ni TriosSeconverter_prive ; essais uniquement sur des
copies et des dossiers isolés, jamais tes vrais types). Plan d'abord. Rapport : tests avec leurs
3 sorties, captures côte à côte, et la liste honnête des différences visuelles qui restent.
