# Notes pour Claude — Vocea

Vocea : dictée et commandes vocales en français, 100 % locales, qui remplacent Dragon.
Le fonctionnement et les commandes sont décrits dans `README.md` (à garder à jour avec le code).

## Pour qui, et ce que ça implique

Le propriétaire du projet a la maladie de Charcot (SLA). Vocea (la voix) et Prunel (le suivi
du regard, `D:\TRAVAIL\YEUX\Prunel`) sont ses moyens principaux d'utiliser l'ordinateur.
- Ses messages sont dictés : lire à travers les erreurs de reconnaissance.
- Sa voix est souvent plus faible le soir : rester tolérant (seuils, variantes, alias).
- Interfaces : grandes cibles, barres de défilement et flèches larges (clic au regard).
- Toute confirmation doit marcher à la voix **et** avec un gros bouton.
- Ne jamais casser la dictée : c'est son clavier. Une régression le bloque.

## Langue et code

- Conversations, commentaires, noms de fichiers et textes d'interface : **français**.
- Python 3.12, environnement dans `.venv` (installé par `installer.ps1`, Python dans `.python`).
- Pas de nouvelle dépendance sans demander (ajouter dans `requirements.txt`).
- Rien ne sort de la machine : pas de service en ligne, modèles dans `models/`.

## Architecture (dossier `vocea/`)

- `__main__.py` : point d'entrée (`python -m vocea [--console] [--micros]`).
- `engine.py` : boucle principale. Micro → Silero VAD → Vosk (commandes courtes,
  grammaire) ou Whisper (`faster-whisper`, GPU) → commande ou texte tapé.
- `audio.py`, `asr.py` : capture et reconnaissance. `textproc.py`, `nombres.py` : mise en forme.
- `commands.py`, `lists.py`, `actions.py`, `macros.py` : commandes, listes intégrées, actions.
- `config.py` : fichiers YAML de `config/`, rechargés à chaud.
- `winapi.py` : appels Windows (frappe Unicode, fenêtres, instance unique).
- `tray.py`, `ui.py`, `editor.py`/`editor_model.py`, `learn*.py`, `reading_ui.py`,
  `overlay.py`, `confirm_ui.py`, `choix_ui.py` (« Vouliez-vous dire ? ») : icône et fenêtres (Tk).
- `ecran.py` : « cliquer <nom> » (UI Automation, comtypes). `acces.py` + `outils/acces/` :
  assistant UIAccess signé (Program Files\Vocea) pour cliquer dans Windows Hello ; à réinstaller
  avec `outils/acces/installer.ps1` après toute modification de `VoceaAcces.cs`.
- `dragon_import.py` : import du vocabulaire et des commandes Dragon (.txt, .xml, .dat).
- `evaluation.py` : analyse des lectures guidées (taux d'erreur).
- `collecte.py`, `collecte_ui.py` : exemples de sa voix (son + bon texte) dans `data/collecte/` :
  corrections après « efface ça », « mal compris », « enregistrer des phrases » (étape 4).
- `installation/` : installateur Inno Setup (`Vocea.iss`, `fabriquer.ps1`), fabriqué sur GitHub
  par `.github/workflows/installateur.yml` (brouillon de release lancé à la main). Il copie le
  code dans `%LOCALAPPDATA%\Programs\Vocea` puis lance `installer.ps1 -SansPause`. Les raccourcis
  pointent sur le lanceur `Vocea.exe` (`outils/lanceur/`, C#), pour que Windows affiche « Vocea ».
- `sons_appris.py`, `sons_ui.py` : sons appris par cœur (mot court, bip, claquement) comparés
  par DTW à ses prises dans `data/sons/`, avant Vosk ; fenêtre « Apprendre un son ».

## Travailler

- **Lire `logs/vocea.log` avant de deviner** la cause d'une erreur de reconnaissance.
- Méthode : écrire ou adapter un test, corriger, relancer les tests.
- Tests : `.venv\Scripts\python.exe -m pytest tests` (≈ 10 s). Les scripts d'essai réels
  (`*_reel.py`, `bout_en_bout`, `demarrage`, `macros_lecture`) sont ignorés par
  `tests/conftest.py` et se lancent à la main. GitHub lance les mêmes tests sous Windows à
  chaque envoi sur `main` et chaque pull request (`.github/workflows/tests.yml`) : un test ne
  doit dépendre ni des fichiers personnels, ni des modèles, ni du GPU.
- Lancer pour essayer : `lancer_console.bat` (journal visible). Une seule instance à la fois :
  arrêter Vocea avant de relancer.
- **Au quotidien, il utilise le Vocea installé par l'installateur** (`%LOCALAPPDATA%\Programs\Vocea`,
  comme les autres utilisateurs), avec ses fichiers personnels dedans. `D:\TRAVAIL\VOCEA` est
  le dossier du code. Une nouvelle version lui arrive par l'installateur, pas par `main`.
- Pour essayer une modification depuis `D:\TRAVAIL\VOCEA`, **arrêter puis relancer Vocea
  soi-même** (le faire lui-même au regard ou à la voix lui coûte beaucoup) : arrêter les deux
  processus `pythonw.exe -m vocea` (le lanceur du `.venv` et son enfant), lancer le Vocea voulu
  (`.venv\Scripts\pythonw.exe -m vocea` depuis son dossier) et vérifier « Prêt (actif) » dans
  son `logs/vocea.log`. Toujours finir en relançant le Vocea installé.
- **Publier une version** (mise à jour, release) : numéro dans `vocea/__init__.py`, workflow
  *Installateur* sur GitHub, relire puis publier la release (README, « Publier une version »).
  **Ensuite, une fois le setup publié, mettre à jour le site kopol.xyz** (`D:\TRAVAIL\KOPOL.XYZ`,
  suivre son `CLAUDE.md`) : pages `vocea/index.html` et `en/vocea/index.html`, liens
  `…/releases/download/vX.Y.Z/Vocea-X.Y.Z-setup.exe`, nom du fichier, « Version … », et textes ou
  captures si des fonctions ont changé. Vérifier que le lien du setup répond avant de fusionner
  la pull request du site : la fusion le met en ligne chez OVH.
- Toujours dire ce qui n'a pas été testé, ne jamais promettre un comportement non vérifié.
- Feuille de route : en bas de `README.md`. Une étape par commit (ou par branche).

## Données personnelles (jamais dans git)

Le dépôt `github.com/Kopolitoo/Vocea` est **public**. Il a été recréé le 30/11/2026 avec un
historique nettoyé (plus aucune donnée personnelle, auteur en adresse noreply). La règle
« Protéger main » interdit de supprimer `main` ou de forcer l'envoi. Avant tout envoi,
vérifier qu'aucune ligne ajoutée ne contient de donnée personnelle. Ces fichiers restent hors
de git (voir `.gitignore`) :
- `config/commandes.yaml`, `config/commandes_dragon.yaml`, `config/vocabulaire*.yaml` :
  ses commandes et son vocabulaire (numéros, adresses, noms). Les commandes génériques
  publiées vont dans `config/commandes_vocea.yaml`, sans rien de personnel.
- `config/reglages_perso.yaml` : ses réglages (menus de l'icône, `set_setting`). Ils passent
  avant `config/reglages.yaml`, la référence publiée, que le code ne modifie jamais.
- `data/` : enregistrements de sa voix et lectures guidées.
- `logs/` : contient le texte dicté.
- `dragon/` : export brut de Dragon, peut contenir des mots de passe.
- Ne jamais écrire en clair un mot de passe ou un numéro sensible dans une commande importée.
- Par prudence, copier `config/` dans `data/sauvegarde_config/` avant toute opération git qui
  change les fichiers (changement de branche, réécriture), et vérifier après.
