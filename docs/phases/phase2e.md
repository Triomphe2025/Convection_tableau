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
