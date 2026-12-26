<p align="center"><img src="graphisme/logo.svg" alt="Logo de Vocea" width="160"></p>

# Vocea — dictée et commandes vocales 100 % locales

Reconnaissance vocale en français qui tourne entièrement sur votre PC (carte
graphique NVIDIA), dans l'esprit de Dragon : dictée dans n'importe quelle
application, commandes vocales, macros souris/clavier, import Dragon.

## Pourquoi Vocea

Vocea est fait **par et pour une personne handicapée** : atteinte de la maladie
de Charcot, elle utilise l'ordinateur avec la voix et le regard. Il a été écrit
avec l'aide de Claude (Anthropic), et s'adresse à toutes les personnes dans le
même cas, **dont la voix change au fil du temps**. D'où ses principes :

- **Fiable avant tout** : la dictée est le clavier de l'utilisateur.
- **Tolérant** avec une voix fatiguée ou plus faible (le soir notamment).
- **Pour une diction qui évolue** : des commandes courtes, faciles et rapides à
  dire sans forcer ni trop articuler, et une reconnaissance qui apprend votre
  voix au fil du temps (collecte de vos corrections et de vos enregistrements).
- **Utilisable sans les mains** : tout se fait à la voix, et les fenêtres ont de
  grandes cibles pour un clic au regard (avec [Prunel](https://github.com/Kopolitoo/Prunel)).
- **Privé** : rien ne sort de la machine, aucun service en ligne.

## Installation

Il faut Windows 10 ou 11 (64 bits), une carte graphique NVIDIA (environ 4 Go de mémoire
vidéo pour le modèle `large-v3`), un micro et une connexion Internet pendant l'installation
(environ 6 Go de place sur le disque).

**Avec l'installateur (le plus simple)**

1. Télécharger `Vocea-…-setup.exe` sur la [page des versions](https://github.com/Kopolitoo/Vocea/releases/latest)
   (ou depuis [kopol.xyz](https://kopol.xyz)) et le lancer. Pas besoin d'être administrateur :
   Vocea s'installe dans `%LOCALAPPDATA%\Programs\Vocea`.
2. Une seule page : raccourci sur le bureau (coché), démarrage avec Windows (décoché),
   assistant d'accessibilité (coché, voir plus bas « cliquer dans Windows Hello »).
   Cliquer *Installer*. Une fenêtre noire montre ensuite le téléchargement de Python et
   des modules (plusieurs minutes, environ 2 Go). Pour l'assistant, Windows demande ensuite
   votre accord (contrôle de compte) : répondre *Oui*. Une mise à jour ne le redemande que si
   l'assistant a changé.
3. Au premier lancement, le modèle Whisper est téléchargé (quelques minutes, icône bleue),
   puis Vocea écoute.
4. Si le micro voulu n'est pas celui de Windows par défaut : menu Démarrer → *Vocea - outils*
   → *Lister les micros*, puis l'indiquer dans `config/reglages_perso.yaml` (section `micro`,
   voir « Configuration »).

En cas d'échec du téléchargement : menu Démarrer → *Vocea - outils* → *Réparer l'installation
de Vocea* (le détail est dans `logs\installation.log`). Une mise à jour s'installe par-dessus
la précédente. La désinstallation (*Paramètres > Applications*) retire le programme, Python et
les modèles, mais garde vos fichiers personnels (commandes, vocabulaire, réglages, voix).

**À la main (depuis le code)**

1. Copier le dossier de Vocea sur le PC.
2. Lancer `installer.ps1` (clic droit → *Exécuter avec PowerShell*). Le script
   installe Python 3.12 dans le dossier, les dépendances et le modèle Vosk.
3. Lancer `lancer_console.bat` une première fois : le modèle Whisper est
   téléchargé automatiquement (quelques minutes), puis Vocea écoute.
4. Choisir le micro avec `lister_micros.bat`, puis l'indiquer dans
   `config/reglages_perso.yaml` (section `micro`, voir « Configuration »).

**Publier une version** : mettre le numéro dans `vocea/__init__.py`, puis sur GitHub,
onglet *Actions* → *Installateur* → *Run workflow* avec ce numéro. GitHub fabrique
l'installateur (`installation/`) et prépare une release en brouillon, à relire puis publier.
Une fois la release publiée, mettre à jour la page Vocea de [kopol.xyz](https://kopol.xyz)
(lien de téléchargement et numéro de version).

## Lancer

| Fichier | Rôle |
|---|---|
| `lancer.bat` | Lance Vocea sans fenêtre (icône à droite de la barre des tâches) |
| `Vocea.exe` | Même chose (installé par l'installateur, `outils/lanceur`) : Windows l'affiche sous le nom « Vocea » |
| `lancer_console.bat` | Lance Vocea avec le journal affiché (pour régler, diagnostiquer) |
| `lister_micros.bat` | Liste les micros pour choisir celui de `reglages.yaml` |
| `installer.ps1` | Réinstalle l'environnement si besoin |

Démarrage en ~6 s (chargement du modèle sur la carte graphique), puis un bip :
Vocea écoute. Pour qu'il démarre **au repos** (rien n'est écrit avant « au travail ») :
menu de l'icône → Réglages rapides → **Démarrer au repos** (réglage `demarrage: etat`).

## L'icône

- **Vert** : au travail (écoute active). **Orange** : au repos. **Gris barré** : micro coupé.
  **Bleu** : chargement. **Rouge** : erreur (survolez l'icône pour le détail).
- **Clic gauche** : couper / rétablir le micro (le micro est réellement fermé).
- **Clic droit** : menu (au travail / au repos, modifier commandes, vocabulaire
  et réglages, import Dragon, journal, quitter).
- Survoler l'icône affiche la dernière phrase reconnue.

## À la voix

- **« au repos »** : Vocea n'écoute plus que **« au travail »**.
- **« annuler »** (votre commande Ctrl+Z) juste après une phrase dont le point final a été
  ajouté après la pause : le point, tapé à part, est annulé avec la phrase (un seul « annuler »).
  « Annulez », souvent écrit ainsi par Whisper, déclenche aussi « annuler ».
- **« efface ça »** : efface la dernière dictée. Si vous la redictez aussitôt, la
  correction est gardée pour apprendre votre voix (voir « Collecte de votre voix »).
- **« mal compris »** : corrige la dernière phrase dictée dans une petite fenêtre.
- **Vosk hésite, Whisper entend presque pareil** : Vosk ne connaît que les commandes ; s'il
  propose une commande complète sans en être sûr (confiance 0.5 à 0.8) et que la phrase
  courte de Whisper lui ressemble à l'écrit ou à l'oreille (« Tapet 2 » / « tape deux »,
  « Tapez contre l'alpha » / « tape contrôle alpha »), c'est la commande, pas du texte.
  Jamais pour éteindre ou redémarrer le PC. Réglages `commandes: accord_vosk_whisper`,
  `accord_confiance_min` (0.5), `accord_score_min` (60).
- **La même erreur redite** : pour un même son, Whisper se trompe toujours de la même façon,
  même dit lentement. Si une phrase courte (6 mots au plus) revient presque identique dans les
  30 s, sans commande reconnue ni autre commande entre les deux, elle n'est pas retapée : une
  fenêtre propose les **3 commandes les plus proches** (ou les 3 programmes, pour « ouvrir … »),
  plus « écrire le texte ». Choisissez à la voix (« numéro 1 »…, « annuler ») ou d'un clic ;
  la fenêtre ne prend pas le clavier et se ferme seule après 30 s. La première fois, le texte
  a été tapé : « efface ça » si besoin. Aucun choix ne va ? Fenêtre ouverte, **redites la
  commande autrement** (6 mots au plus) : elle n'est pas tapée, de nouveaux choix la
  remplacent (une phrase plus longue est tapée normalement). « open » collé au nom
  (« OpenCLUD ») propose aussi les programmes. Une commande bien comprise ferme la fenêtre.
  Réglage `commandes: proposer_si_repete` (`false` pour ne plus la voir).
- **Pause avant une commande** : une pause (0,45 s par défaut) sépare une commande du
  texte ; la commande seule est reconnue plus vite et plus sûrement. Menu de l'icône →
  Réglages rapides → **Pause avant une commande** pour la raccourcir ou l'allonger
  (0,3 à 1 s). Dans ce menu, **Commande seule** : une commande n'est exécutée que dite
  seule, entre deux pauses ; dite d'un trait après du texte (« ça marche, tapez
  entrée »), elle est tapée comme du texte. Sans ce réglage, Vocea la reconnaît aussi
  en fin de phrase.
- **« enregistre une macro »** … **« fin de macro »** : enregistre souris + clavier
  (fichier dans `macros/`) ; **« rejoue la macro »** rejoue la dernière.
- Ponctuation dictée : virgule, point (en fin de phrase), point à la ligne,
  à la ligne, nouveau paragraphe, point d'interrogation, point d'exclamation,
  points de suspension, point-virgule, deux-points, ouvrez/fermez les
  guillemets, ouvrez/fermez la parenthèse, arobase.
  Whisper ponctue aussi tout seul : les deux fonctionnent ensemble.
  Autres mots pour une ponctuation, reconnus seulement **dits seuls** (dans une phrase, le mot
  garde son sens) : `ponctuation_alias` dans `reglages_perso.yaml`, par exemple
  `{coma: virgule, dot: point, point ligne: point à la ligne}`. Pour une commande (« toc » pour
  « pam »), utilisez un alias dans l'éditeur de commandes. Pour choisir des mots bien reconnus
  avec votre voix : « enregistrer des phrases » → *Mots à essayer*.
- **« activer toutes majuscules attention danger »** → ATTENTION DANGER ;
  **« activer toutes minuscules … »** → tout en minuscules (aussi « activez », « toute
  majuscule », « tout en majuscules » après le verbe). Seulement en début de phrase.
- Code : **« camel nom utilisateur »** → `nomUtilisateur`, **« snake »** → `get_user_id`,
  **« pascal »**, **« constante »** → `MAX_RETRY`, **« kebab »**, **« collé »**.

## Commandes à listes et fenêtres (intégrées)

- **Taper une touche** : « tapez entrée » (ou « taper un trait »), « touche tabulation », « appuie sur échap »,
  « tape bas trois fois », « tape F5 », « tapez page suivante » / « page précédente » ;
  combinaisons : « contrôle s », « taper contrôle maj sierra », « alt F4 »,
  « tapez maj page suivante ».
- **Taper un symbole, une lettre, un chiffre** : « tape moins » (-), « tape underscore » (_), « tape arobase »,
  « tape parenthèse ouvrante », « tape B », « taper maj bé » (B), « taper maj i grec » (Y), « tape e accent aigu »,
  « tape sept », « taper un » (le chiffre 1, comme « taper 1 »).
  Les lettres simples (« taper bé ») se confondent à l'oreille (o/haut, q/k, c/s, j/g) :
  l'alphabet phonétique (« taper oscar ») est plus sûr. Quand Whisper écrit un sigle comme
  « TPL » ou « KPD », Vocea tape la dernière lettre ; en contrepartie, « TPE » ou « KPI »
  dicté **seul** tape « e » ou « i » (dans une phrase, le sigle est écrit normalement).
  « ^ » : « taper chapeau ».
- **Cliquer par son nom** : « cliquer valider », « clique sur le bouton Annuler », « clic droit
  sur Fichier », « double clic sur Documents ». Vocea lit les noms des boutons, menus, liens,
  onglets… de la fenêtre active et des menus ouverts (UI Automation de Windows, comme les
  lecteurs d'écran), clique au centre puis remet le pointeur à sa place. Un nom partiel suffit ;
  vos commandes de même nom passent avant. Introuvable : rien n'est tapé, la vignette le dit.
  Les boutons les plus courants (« cliquer » ou « clique » + oui, non, OK, annuler, valider,
  fermer, enregistrer, suivant, terminer, continuer) sont reconnus par Vosk, plus fiable sur
  une phrase aussi courte ; les autres passent par Whisper. Pour les enregistrer avec votre voix :
  « enregistrer des phrases » → *Boutons*.
  **Plusieurs éléments de même nom** : des pastilles jaunes numérotées s'affichent à côté de
  chacun ; dites « numéro 2 » (ou « deux », « cliquer deux », « le premier ») pour choisir,
  « annuler » pour les retirer. Elles disparaissent aussi après 30 s ou à la commande suivante.
  Dans les fenêtres de Vocea (éditeur, aide-mémoire…), invisibles pour UI Automation, Vocea lit
  lui-même ses boutons, cases et onglets : « cliquer enregistrer », « cliquer aide-mémoire ».
- **Windows Hello, contrôle de compte et programmes administrateur** (« cliquer OK », « cliquer
  oui », « cliquer suivant » dans un installateur) : Windows cache ces fenêtres et refuse
  les clics simulés. Il faut l'**assistant d'accessibilité** `VoceaAcces.exe` (statut
  « UIAccess », comme Dragon ou le Narrateur) : `outils\acces\installer.ps1` le compile, le signe
  avec un certificat créé sur ce PC (clé privée supprimée ensuite), l'installe dans
  `C:\Program Files\Vocea` (droits administrateur). Il n'agit que dans Windows Hello, la
  question du contrôle de compte et les fenêtres des programmes lancés en administrateur (jamais
  l'écran de connexion), et n'obéit qu'aux programmes du dossier de Vocea ; journal :
  `%LOCALAPPDATA%\Vocea\acces.log`. Retirer : `outils\acces\desinstaller_admin.ps1` en
  administrateur. Contrôle de compte : choisir le niveau « ne pas estomper mon Bureau » ; sur
  le bureau sécurisé (écran assombri), aucun logiciel ne peut cliquer. Ses boutons restent
  illisibles même pour l'assistant : « cliquer non » appuie sur Échap, « cliquer oui » sur
  Maj+Tab puis Entrée (le focus est sur « Non » par défaut).
  **Clics à la souris** (« pam », clic droit, double clic) : tant qu'un programme lancé en
  administrateur est au premier plan (PowerShell administrateur, moniteur de ressources…),
  Windows jette tous les clics de Vocea, même ailleurs à l'écran. Vocea fait alors faire le
  clic par l'assistant, à la position du curseur.
- **Épeler** avec l'alphabet : alpha, bravo, charlie, delta, écho, François, golgoth, haricot,
  india, juliette, kilo, lima, mike, Noël, oscar, papa, Québec, Roméo, sierra, tango, uniforme,
  victor, wagon, xylophone, youpi, zoulou. « tape alpha » → a, « tape maj bravo » → B
  (« maj » ou « majuscule »),
  « tape alpha bravo charlie » → abc, « tape contrôle alpha » → Ctrl+A.
- **Ouvrir un programme** du menu Démarrer ou du bureau : « ouvre Brave » (ou « open Brave »),
  « lance Visual Studio Code » ou « ouvre VS Code » (initiales), « ouvre la calculatrice »
  (liste mise à jour toutes les 30 min). La fenêtre du programme passe au premier plan, sauf si
  vous êtes allé dans une autre fenêtre pendant son démarrage. **Déjà ouvert** : sa fenêtre
  revient au premier plan (restaurée si elle était réduite) au lieu de le relancer ; reconnu par
  son programme (.exe, application du Store) ou par son titre (« … – Bloc-notes »).
  Un programme absent du menu Démarrer (ex. version portable) : créez une commande
  avec l'action « Lancer ».
- **Ouvrir un dossier de Windows** dans l'explorateur de fichiers, même sans raccourci sur
  le bureau : « ouvrir ordinateur » (ou « ce PC », ou le nom que vous avez donné à « Ce PC »
  dans l'explorateur : Vocea le lit dans Windows), « ouvrir mes documents », « ouvrir images »,
  « ouvrir vidéos », « ouvrir musique », « ouvrir téléchargements ». Un autre dossier : créez
  une commande avec l'action **« Ouvrir un dossier »** (bouton *Parcourir…* dans l'éditeur ;
  `dossier: D:\TRAVAIL` dans `commandes.yaml`, `%USERPROFILE%` et `shell:` acceptés).
- **Fenêtres** : agrandir / réduire la fenêtre, fenêtre suivante / précédente,
  afficher le bureau, fermer la fenêtre (comme la croix), quitter l'application
  (toutes ses fenêtres ; le programme peut proposer d'enregistrer).
- Vos commandes passent toujours en priorité (phrase identique).

## Commandes avec une partie variable

Une seule commande pour toute une famille de phrases. Dans la phrase :
- `<liste>` est la partie variable ;
- `[a/b]` désigne des mots facultatifs ;
- dans l'action, `{liste}` est remplacé par ce qui a été dit.

```yaml
commandes:
  "allume [la/le/l'] <appareil>": {domotique: "allume {appareil}"}
  "<ampoule> à <nombre> [pour cent]": {domotique: "{ampoule} à {nombre} %"}
  "ouvre l'onglet <nombre>": {touches: "ctrl+{nombre}"}
```

- **Les listes :**
  - `<nombre>`, fournie avec Vocea : de 0 à 100, en chiffres ou en lettres ;
  - vos listes, dans `config/listes.yaml` (personnel, jamais publié) : `listes: {dossier: [documents, images]}` ;
  - celles de Nestor (voir « Nestor ») : `<appareil>`, `<ampoule>`, `<imprimante>`, `<couleur>`.
- **Reconnaissance :** Vosk reçoit les phrases toutes faites, avec les nombres de 5 en 5. Whisper
  accepte tous les nombres (« lumière à 37 % »). La phrase doit correspondre **entièrement** au
  modèle, sinon elle est tapée comme de la dictée : « il faut que j'allume la lumière » reste
  du texte. Un élément de liste mal entendu est comparé de façon approchée.
- **Priorités :** les commandes de Vocea (« éteins l'ordinateur » arrête le PC) et vos commandes
  exactes passent avant. Un modèle propre à une application n'est reconnu que par Whisper.

## Nestor (domotique)

L'action **Domotique** envoie une phrase à Nestor, l'assistant local (projet séparé, ex-« Maison »,
`http://127.0.0.1:8765`, réglage `domotique`) qui pilote les prises et les ampoules, et bientôt
les notes, les tâches et l'agenda.
- **Mot-clé « Nestor » (réglage `domotique: mot_cle`) :** une phrase dictée qui commence par
  « Nestor » est envoyée **entière** à Nestor, qui la comprend lui-même, avec ce qui a été dit
  tel quel (majuscules, ponctuation) : « Nestor, ajoute du pain à la liste des courses »,
  « Nestor, crée une liste appelée Cartons », « Nestor, montre la liste des courses »,
  « Nestor, allume la lumière ». Vos commandes qui commencent par « nestor » dans
  `config/commandes.yaml` passent d'abord (« Nestor, historique de la consommation »). Sans le
  mot-clé, la phrase reste de la dictée. Un mot-clé un peu mal entendu (« Nestore ») est
  accepté. Une commande « nestor … » proposée par Vosk est toujours vérifiée par Whisper (Vosk
  ne connaît que des phrases toutes faites et pourrait prendre une phrase libre pour une
  autre).
- **Questions de Nestor :** « Nestor, crée une liste » → « Comment voulez-vous appeler la
  nouvelle liste ? ». La question s'affiche dans une fenêtre (gros bouton « Annuler ») ; la
  phrase suivante est la **réponse** : elle est envoyée à Nestor, pas tapée. « Annule » ou le
  bouton abandonne ; sans réponse, tout est oublié au bout de 30 s (`attente_reponse_s`).
  Les questions peuvent s'enchaîner (« ajoute une tâche » → son nom → le rappel).
  « Nestor. » dit seul : la phrase suivante est pour Nestor.
- **Réponse :** deux notes claires, et la réponse de Nestor dans la vignette (« Lumière à 50 % »).
  En cas d'échec, le son d'erreur et le message.
- **Question Oui / Non** de Nestor (« La 3D consomme 18 watts. L'éteindre ? ») : la fenêtre de
  confirmation s'ouvre. Répondez par « je confirme » ou avec le gros bouton ; sans réponse, tout
  est annulé au bout de 15 s.
- **Listes à jour :** Vocea relit les noms des appareils dans Nestor au démarrage, puis toutes
  les minutes. Nestor peut donc être lancé après Vocea.
- **Nestor arrêté :** la dictée n'est pas touchée. Les phrases des modèles sont tapées comme
  du texte, et une action Domotique affiche « Nestor ne répond pas ».

## Commandes et vocabulaire (fenêtre d'édition)

Onglet **Aide-mémoire** (menu de l'icône → **Aide-mémoire des commandes…**, ou « ouvrir
l'aide-mémoire ») : toutes les commandes fournies avec Vocea, par thème (écoute, ponctuation,
fenêtres, raccourcis, touches, alphabet, nombres, code…), en lecture seule, avec recherche.
Dans l'onglet Commandes, le filtre « Origine » sépare vos commandes de celles fournies.
Dans les trois listes, taper une lettre (« tape tango ») va à la première ligne qui commence
par cette lettre ; la même lettre encore passe à la suivante.

Menu de l'icône → **Commandes et vocabulaire…**, ou à la voix : **« ouvrir explorateur de
commandes »** / **« ouvrir explorateur de vocabulaire »** (ouvre directement le bon onglet).
La fenêtre s'ouvre en grand ; les listes se trient par colonne, dans l'ordre alphabétique
sans tenir compte des accents ni des majuscules.
- **Commandes** : recherche, filtre par application et « Afficher : toutes / actives /
  désactivées », liste avec l'origine (vous / Dragon). À droite : phrase, application, et la
  suite d'actions (texte, touches avec bouton **Capturer…**, souris, pause, macro, programme,
  autre commande, action de Vocea). Une commande Dragon modifiée devient la vôtre ;
  « Désactiver » (vos commandes comme celles de Dragon) la fait ignorer sans la supprimer.
  **Dupliquer** crée une nouvelle commande avec les mêmes actions : il reste à changer la
  phrase (sélectionnée, prête à être dictée) puis « Enregistrer ».
- **Secrets** (mots de passe, numéro de carte…) : action « Secret ». Seul son nom est dans
  la commande ; la valeur, saisie dans un champ masqué, va dans le **coffre de Windows**
  (Gestionnaire d'identification, chiffré avec votre session, propre à ce PC). À la commande,
  **Windows Hello** (visage, empreinte ou code PIN) vérifie que c'est vous, puis Vocea tape le
  secret dans la fenêtre active, touche par touche : jamais dans le presse-papiers, le journal,
  la vignette ni les fichiers. Refusé pendant l'enregistrement d'une macro. Pendant que
  Windows Hello attend, Vocea reste à l'écoute (« cliquer OK », « cliquer annuler ») ; la suite
  de la commande (ex. Entrée) part une fois le secret tapé.
- **Autres façons de dire une commande** : une par ligne, 9 lignes visibles et un ascenseur
  pour les suivantes ; bouton **Apprendre en la prononçant…**.
- **Vocabulaire** : mot tel qu'il s'écrit, formes mal entendues à corriger,
  case « prioritaire », bouton **Apprendre en le prononçant…**. La casse du mot est imposée
  partout : écrit « Vocea », « NASA » ou « useState », il sort toujours ainsi.
- L'éditeur réécrit `commandes.yaml` et `vocabulaire.yaml` (les commentaires
  d'exemple sont remplacés par un mode d'emploi en tête de fichier).

## Configuration (dossier `config/`, rechargée automatiquement à l'enregistrement)

- `commandes_vocea.yaml` — commandes **fournies avec Vocea** (raccourcis courants :
  copie ça, nouvel onglet, fermer l'onglet, afficher toutes les fenêtres, « sélectionne la
  ligne », clics…).
  Publié sur GitHub : rien de personnel ici. Dans l'éditeur, une commande fournie se
  désactive ; si vous la modifiez, votre version va dans `commandes.yaml`.
- `commandes.yaml` — **vos** commandes : texte, raccourcis, souris, macros,
  programmes, enchaînements, plus vos alias et vos commandes désactivées.
  Prioritaire sur les commandes fournies. **Jamais publié** (`.gitignore`).
  Des commandes propres à une application sont possibles.
- `vocabulaire.yaml` (et `vocabulaire_appris.yaml`, `vocabulaire_dragon.yaml`) — mots
  prioritaires, orthographe/casse imposée, remplacements. **Jamais publiés.**
- `reglages.yaml` — la **référence** : tous les réglages expliqués (micro, modèle,
  réactivité, typographie, réglages par application : « à la ligne » = Maj+Entrée
  dans Claude, WhatsApp, Discord… ; mode code dans VS Code). Remplacé à chaque mise à
  jour : ne le modifiez pas.
- `reglages_perso.yaml` — **vos** réglages : ce que vous changez par les menus de
  l'icône (Réglages rapides, position de la vignette…) ou à la main (menu → *Modifier
  mes réglages*). Recopiez une ligne de `reglages.yaml` avec sa section et changez la
  valeur : elle passe avant la référence. **Jamais publié**, jamais touché par une mise
  à jour.

## Import Dragon

Menu de l'icône → **Importer depuis Dragon…**, ou en ligne de commande :

```
.venv\Scripts\python.exe -m vocea.dragon_import vocabulaire export_vocabulaire.txt
.venv\Scripts\python.exe -m vocea.dragon_import commandes MyCommands.xml
```

- Vocabulaire (Dragon : *Vocabulaire → Exporter…*, liste des mots
  personnalisés au format **.txt**) → `config/vocabulaire_dragon.yaml`.
  Les mots avec forme orale (`écrit\dit`) deviennent des remplacements.
  Le fichier `.Top` n'est pas un export : c'est le vocabulaire complet de
  Dragon, dans un format binaire propriétaire.
- Commandes (Dragon : *Outils → Navigateur de commandes → Exporter*), au
  format binaire **.dat** ou **.xml** → `config/commandes_dragon.yaml`.
  Converties : texte et autotexte, raccourcis clavier, commandes pas-à-pas
  (touches, pauses, texte, lancement de programme), scripts simples
  (`SendKeys`, `SendSystemKeys`, `Wait`, `ButtonClick`, `SetMousePosition`,
  `AppBringUp`, `ShellExecute`, `HeardWord`), commandes propres à une
  application, **macros souris/clavier enregistrées dans Dragon** (converties
  dans `macros/dragon/`). Non converties (listées dans
  `config/import_dragon_rapport.txt`) : commandes à listes `<…>`, scripts avec
  conditions/variables.
- Macros Dragon : chaque clic est rejoué **par rapport à la fenêtre** où il a été
  enregistré (même programme, même type de fenêtre, titre le plus proche). Si
  cette fenêtre n'est pas ouverte, la macro n'est pas jouée (bip grave) : aucun
  clic au hasard. Les macros « maintenir … » laissent volontairement la touche
  ou le bouton enfoncé jusqu'au « relâcher … » correspondant.
- **Données sensibles** : les commandes qui tapent un mot de passe, un numéro
  de carte ou de compte, un n° de sécurité sociale… ne sont **pas recopiées en
  clair** (elles sont listées dans le rapport). Pour les importer quand même :
  `python -m vocea.dragon_import commandes fichier.dat --inclure-sensibles`.
- Les fichiers importés sont régénérés à chaque import ; vos modifications vont
  dans `commandes.yaml` / `vocabulaire.yaml`, qui sont prioritaires.

## Apprendre une prononciation

Quand un mot ou une expression se dit autrement qu'il ne s'écrit (sigle, nom
propre, terme technique) : menu de l'icône → **Apprendre une prononciation…**,
ou dites **« apprends un mot »**.

1. Tapez le mot tel qu'il doit s'écrire (ex. `NC2I`).
2. « Écouter », puis prononcez-le 3 fois avec une pause entre chaque.
3. Vocea affiche ce que Whisper a compris (`ENNEC 2I`, `Ennec2i`…) : laissez
   cochées les formes à remplacer, puis « Enregistrer ».

Effet immédiat : ces formes seront écrites `NC2I` en dictée, et le mot est
envoyé en priorité à Whisper. Fonctionne aussi pour le nom d'une commande.
Les apprentissages sont dans `config/vocabulaire_appris.yaml` (modifiables) et
les enregistrements dans `data/prononciations/` (serviront à entraîner Whisper
sur votre voix). Décochez une forme qui est aussi une expression courante :
elle serait remplacée partout.

## Collecte de votre voix (pour mieux la reconnaître)

Pour entraîner plus tard Whisper sur votre voix (feuille de route, étape 4),
Vocea garde des exemples : un son et le bon texte. Tout reste dans
`data/collecte/` (jamais envoyé, jamais dans git), un dossier par source et par
jour, avec un `index.jsonl` (`ecrit` = bon texte, `entendu` = ce que Whisper avait compris).

- **Corrections** : vous dictez, **« efface ça »**, puis vous redictez la même
  phrase dans les 30 secondes. Le son effacé et le texte redicté sont gardés
  quand vous continuez (dictée ou commande suivante). Rien n'est gardé si la
  nouvelle phrase est identique ou trop différente (vous avez changé d'avis).
  Si la correction est elle aussi effacée, c'est la suivante qui compte.
- **« mal compris »** (ou « corrige la phrase ») : une fenêtre montre la dernière
  phrase. Tapez ou dictez le bon texte (il remplace le texte sélectionné), puis
  **« valider »** ou le gros bouton *Valider*. *Réécouter* rejoue le son ;
  « annuler » ferme sans rien garder.
- **« enregistrer des phrases »** : écrivez des expressions ou des commandes (une
  par ligne), ou ajoutez-en d'un clic : *Mes mots et commandes difficiles*
  (commandes aux mots inconnus de Vosk, mots prioritaires du vocabulaire),
  *Alphabet* (« taper alpha »… « taper zoulou »), *Lettres* (« taper a », « taper b »…), *Touches*, *Symboles*,
  *Combinaisons* (« contrôle s », « alt F4 »), *Chiffres et accents*,
  *Ponctuation*, *Commandes de Vocea* (« efface ça », « au repos »…), *Mots à essayer*
  (mots courts candidats pour vos commandes les plus utilisées et mal reconnues : clic, virgule,
  point, point à la ligne, annuler, entrée, au repos ; une fois enregistrés, on mesure lesquels
  Vocea reconnaît le mieux avec votre voix avant d'en faire des alias). Réglez le
  nombre de répétitions avec − et + (5 par défaut), *Commencer*, puis dites
  chaque phrase avec une pause. À la voix : « passer », « refaire » (efface la
  dernière prise), « arrête l'enregistrement ».

## Sons appris par cœur (mot court, bip, claquement)

Vosk et Whisper devinent des mots français : un « pam » dit à voix basse peut devenir « Fin »
ou « Femme ». Un **son appris** n'est pas deviné : Vocea le compare directement à vos propres
prises. Cela marche pour un mot court (« pam », « clic »), mais aussi pour un simple bruit :
un bip, une note à la bouche, un claquement de langue ou de consonne. Utile si la parole
devient difficile.

Menu de l'icône → **Votre voix** → **Apprendre un son…** (ou « apprendre un son ») :
1. écrivez le nom du son (« pam », « bip aigu »…) et choisissez la **commande lancée** (vos
   commandes, celles de Vocea, la ponctuation, ou une commande à liste comme « tape entrée ») ;
2. **Enregistrer**, puis faites le son 10 fois (réglage `prises`) avec une pause entre chaque
   fois, si possible aussi avec la voix fatiguée ;
3. **Essayer** : faites le son, Vocea dit lequel il reconnaît (sans rien lancer), et à quelle
   distance de vos prises.

Les phrases déjà dites dans « Enregistrer des phrases » avec le nom du son comptent comme
prises, à l'orthographe près (« Click » reprend vos « clic »). Plusieurs sons peuvent lancer la
même commande (« pam », un bip et « Click » → pam) : ils ne se gênent pas, pas plus que vos
alias (« glorbaf » ne bloque pas « glorbix »). Les autres enregistrements courts servent
d'exemples **à ne pas confondre** : un son n'est lancé que s'il est proche de ses prises **et**
nettement plus proche que tout le reste ; sinon, Vosk et Whisper prennent le relais comme
avant. Il faut au moins 3 prises. *Effacer la dernière prise*, *Réécouter*, *Supprimer ce son*
(confirmé par le bouton ou « je confirme »). Le journal note chaque son reconnu ou écarté, avec
sa distance et le rival le plus proche, et chaque essai. Un son peut aussi réveiller Vocea (commande « au
travail »). Choisissez des sons bien distincts : « toc » se confond avec « tac » et « top ».

Mesuré sur 620 enregistrements courts (chaque prise comparée aux autres) : pam, clic, bim,
dot, chut, dodo, cancel reconnus 5 fois sur 5, coma 4 sur 5, aucun déclenchement à tort hors
« tac » pris pour « toc ». Environ 40 ms par son court. Pas encore essayé au micro.
**Écoute au volume** : le détecteur de parole (Silero) se déclenche parfois trop tard ou pas du
tout sur une voix fatiguée (début du « pam » coupé). Un son bref et isolé est donc aussi repéré à
son volume, et comparé aux sons appris seulement, avec un seuil strict (`seuil_volume` 0.08) ; la
dictée n'est pas concernée. Le journal note « Son au volume ». Réglages `sons_au_volume`,
`volume_ecart_db`, `volume_min_db`, `volume_duree_max_ms` (section `detection_parole`). Limite : un
bruit sans rien d'une voix (bip pur, claquement) reste ignoré.

**Apprentissage en route** : quand le son appris n'a pas reconnu votre « pam » mais que Vosk en
est sûr (confiance 0.95 ou plus), ce pam devient une prise de plus (fichier `auto_…`, 40 au
plus par son, les plus anciennes oubliées). Le son apprend ainsi votre voix de tous les jours,
fatiguée ou basse, pas seulement celle de la fenêtre. Les sons proches d'un son appris mais pas
retenus sont gardés dans `data/sons/_a_verifier` (300 au plus) pour mesurer et régler le seuil.

**Sons brefs** : un « pam » rapide ou chuchoté peut durer moins que la durée minimale d'une
prise de parole (`detection_parole: duree_min_ms`, 150 ms) ; il était jeté sans trace. Dès
64 ms (`son_court_min_ms`), il est maintenant comparé aux sons appris, et à eux seuls : jamais
de dictée ni de Vosk ou Whisper pour un son si bref. Le seuil est plus strict (`seuil_court`
0.08). Le journal note
chaque son bref proche d'un son appris (« Son court … »), pour compter ces ratés. Dans
« Apprendre un son », ces sons brefs sont aussi enregistrés : apprenez quelques « pam »
rapides et chuchotés.

**Bruit de fond** : la comparaison retire le bruit de fond du micro. Sans cela, des prises faites
avec la réduction de bruit de Windows ne ressemblaient plus aux « pam » dits sans elle (ou
l'inverse, par exemple après une mise à jour), et il fallait répéter.

**Reconnu de justesse** : quand le son appris est le plus proche, mais qu'un autre mot n'est pas
loin, Vosk écoute aussi. S'il entend une autre commande (« page en bas »), c'est elle ; sinon
c'est le son appris (« Son appris de justesse » dans le journal), au lieu d'être jeté comme bruit
ou dicté. Réglages `seuil_doute` (0.12 ; 0 pour ne plus le faire) et `marge_doute` (1.0). Un son qui
allait être jeté comme bruit a une dernière chance, plus souple (`seuil_jete`, `marge_jete`).

Rangement : `data/sons/` (jamais dans git). Réglages `sons_appris` dans `reglages_perso.yaml` :
`actif`, `seuil` (0.15 ; plus petit = plus strict), `duree_max_s` (2 s), `prises` (10),
`apprendre_en_route`, `confiance_vosk` (0.95), `garder_hesitations`, `sons_courts`,
`seuil_court`, `seuil_volume`, `seuil_doute`, `marge_doute`.

Menu de l'icône → **Votre voix** : ces fenêtres, le total enregistré
(collecte, prononciations, lectures guidées et sons appris) et le dossier des enregistrements.
Réglages dans `reglages_perso.yaml`, section `collecte` (`corrections: false` pour ne
plus garder les corrections, `delai_correction_s`, `repetitions`).

## Lecture guidée (mesurer la reconnaissance sur votre voix)

Menu de l'icône → **Lecture guidée (test de reconnaissance)…**. Une fenêtre
affiche une à une des phrases pièges (`config/lecture.txt`, modifiable) :
lisez-les naturellement. Avant chaque phrase, un décompte (« Attendez… 3, 2, 1 », puis
« À vous ! » en vert) laisse le temps de respirer et dit quand parler : ce qui est dit
pendant le décompte est ignoré. Sa durée se règle avec − et + dans la fenêtre (3 s par
défaut, `lecture: decompte_s` dans `reglages_perso.yaml`). Vocea passe à la suivante tout seul après un silence,
quand la phrase a été entendue. Une pause au milieu d'une phrase ne fait pas passer
à la suivante : Vocea attend la suite (jusqu'à 20 s). Si vous commencez la phrase
suivante sans finir, il s'en aperçoit et range chaque morceau à sa place. Un bruit
vous a fait passer trop tôt ? **« retour »** (ou « phrase précédente », ou le bouton
◀) efface la phrase précédente et la fait relire. Autres commandes à la voix :
« suivante », « recommence » (ou « encore »), « terminer la lecture » ; et les gros
boutons. Les textes inventés par Whisper sur un bruit (« Merci d'avoir regardé cette
vidéo ») sont ignorés. Pendant la lecture, rien n'est tapé ni exécuté.

À la fin (ou « Terminer et analyser »), une analyse compare chaque phrase au
texte d'origine — en direct, puis avec plusieurs modèles et réglages — et ouvre
un rapport : taux d'erreur, phrases exactes, commandes reconnues, temps, et le
détail mot à mot. Les enregistrements sont dans `data/lecture/` ; menu
« Analyser la dernière lecture » pour rouvrir le rapport.

## Fonctionnement

```
Micro → Silero VAD (fin de phrase après 450 ms de silence)
      → son appris (comparé à vos prises, ≈ 40 ms) ? → action
      → phrase courte ? → Vosk avec grammaire des commandes (≈ 30 ms) → action
      → sinon Whisper large-v3-turbo sur GPU (≈ 0,3 s) → commande ? → action
                                                     → sinon mise en forme → texte tapé
```

- Le texte est tapé en Unicode (indépendant du clavier AZERTY), ou collé via le
  presse-papiers pour les longs textes (le presse-papiers est restauré).
- Entre deux phrases dans la même fenêtre, Vocea gère l'espace et la majuscule.
  Un vrai clic ou une vraie frappe au clavier réinitialise ce contexte.
- Rien ne sort de la machine : les modèles sont dans `models/`.

## Limites connues (version 0.1)

- Vocea ne peut pas taper dans une fenêtre lancée en administrateur (sécurité
  Windows) sauf s'il est lui-même lancé en administrateur. Tant qu'une telle fenêtre est au
  premier plan, ses raccourcis (« réduis la fenêtre »…) restent bloqués ; les clics passent par
  l'assistant d'accessibilité s'il est installé.
- Après un clic au milieu d'un texte existant, Vocea ne connaît pas le texte
  autour : la première phrase garde la majuscule de Whisper.

## Tests

Tests automatiques (une dizaine de secondes, sans GPU ni modèles) ; GitHub les lance aussi
sous Windows à chaque envoi sur `main` et à chaque pull request :

```
.venv\Scripts\python.exe -m pytest tests
```

Essais réels, à lancer à la main (micro, GPU, fichiers WAV ou vraie souris) :

```
.venv\Scripts\python.exe tests\test_bout_en_bout.py dossier_de_wav
.venv\Scripts\python.exe tests\test_apprentissage_reel.py dossier_de_wav
.venv\Scripts\python.exe tests\test_demarrage.py
.venv\Scripts\python.exe tests\test_cliquer_reel.py
```

## Feuille de route

1. ~~Éditeur graphique des commandes et du vocabulaire.~~ Fait.
2. ~~« clique sur Valider » : lecture des boutons via Windows UI Automation, numéros
   affichés en cas d'ambiguïté.~~ Fait.
3. Commandes avec listes (« ouvre <dossier> ») pour couvrir plus de commandes Dragon.
   - ~~Commandes avec une partie variable (`<liste>`, `[facultatif]`, `{liste}`) et action
     Domotique (Maison)~~ Fait.
   - Choisir les éléments d'une liste dans l'éditeur (aujourd'hui : `config/listes.yaml`).
4. Mieux reconnaître votre voix :
   - ~~Collecte des corrections, de « mal compris » et de phrases enregistrées~~ Fait.
   - ~~Les mots de vos commandes inconnus de Vosk ajoutés aux mots favoris de Whisper~~ Fait
     (mesuré : commandes bien comprises par Whisper 241 → 286 sur 492, dictée inchangée).
   - ~~Sons appris par cœur : mots courts et bruits comparés à vos prises, avant Vosk~~ Fait.
   - Vosk : reconnaître les commandes aux mots inconnus par leurs formes entendues.
   - Entraînement LoRA de Whisper large-v3 quand il y aura 1 à 2 h de votre voix,
     adopté seulement s'il ne dégrade pas la lecture guidée (retour arrière par `modele:`).
   - Moins de mots inventés par Whisper (mots absents du dictionnaire) : les repérer dans
     le journal, puis les signaler ou les corriger par le vocabulaire.
   - « annuler » et « pam » parfois à répéter 2 ou 3 fois en début de séance : à mesurer
     dans le journal (Vosk, sons appris) avant de changer les seuils.
5. Ignorer ce qui est dit à l'enceinte Alexa : une phrase qui commence par « Alexa » n'est
   ni écrite ni prise pour une commande (et la suite, tant que l'enceinte répond).
6. ~~Dates : « 0302-1980 », « 04 01 2027 » écrits par Whisper → 03/02/1980, 04/01/2027 ;
   format au choix (réglage `format_date`, menu de l'icône → Format des dates)~~ Fait.
   « lundi 4 janvier 2027 » reste en toutes lettres (le nombre en chiffres).
7. Fenêtre lancée en administrateur au premier plan : ~~les clics passent par l'assistant
   d'accessibilité~~ Fait. Reste : les raccourcis et la dictée dans cette fenêtre.
8. Manuel d'utilisation avec captures d'écran, voire courtes vidéos.
9. Choisir où sont les fichiers du profil (commandes, vocabulaire, réglages, macros, voix),
   séparés du programme : aujourd'hui ils sont dans le dossier de Vocea. Y penser à
   l'installation (reprendre un profil existant) et pour les sauvegardes.

## Contribuer

Un problème, un mot mal reconnu, une idée ? Ouvrez une
[issue](https://github.com/Kopolitoo/Vocea/issues/new/choose), en français ou en
anglais. Ne collez jamais un journal entier : il contient tout ce que vous avez dicté.

## Licence

Vocea est sous licence [MIT](LICENSE). Les modèles de reconnaissance
(Whisper, Vosk, Silero VAD) sont téléchargés à l'installation et gardent leurs
propres licences. L'installateur contient [uv](https://github.com/astral-sh/uv) (licence MIT
ou Apache 2.0), qui installe Python et les modules.
