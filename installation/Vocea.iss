; Installateur de Vocea (Vocea-<version>-setup.exe), fait avec Inno Setup 6
; (https://jrsoftware.org/isinfo.php), sur le modèle de celui de Prunel.
;
; Copie Vocea dans le dossier de l'utilisateur (%LOCALAPPDATA%\Programs\Vocea : pas besoin
; d'être administrateur, et Vocea peut y écrire ses réglages, son journal et ses modèles),
; puis lance installer.ps1 qui télécharge Python 3.12, les modules et le modèle Vosk.
; Le modèle Whisper est téléchargé au premier lancement de Vocea.
; Ajoute Vocea au menu Démarrer, au bureau (coché) et, si on le coche, au démarrage de Windows.
; Désinstallation : « Paramètres > Applications ». Les fichiers personnels (config\ hors
; référence, data\, logs\vocea.log, macros enregistrées) ne sont jamais effacés.
;
; Fabriqué par installation\fabriquer.ps1 (sur GitHub, voir .github/workflows/installateur.yml) :
;   ISCC.exe /DAppVersion=0.1.0 /DSource=<dossier du dépôt> /DOutputFolder=<dossier> Vocea.iss
; Le dossier source est une copie propre du dépôt (rien d'ignoré par .gitignore) et contient
; outils\uv\uv.exe, téléchargé par fabriquer.ps1.
;
; Enregistré en UTF-8 AVEC BOM : Inno Setup lit alors correctement les lettres accentuées.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Source
  #define Source ".."
#endif
#ifndef OutputFolder
  #define OutputFolder "..\build\installateur"
#endif

[Setup]
; Identifie Vocea dans Windows : ne jamais le changer, sinon une mise à jour serait un
; deuxième programme.
AppId={{4D34C801-196D-4381-80F5-B10427887E0B}
AppName=Vocea
AppVersion={#AppVersion}
AppVerName=Vocea {#AppVersion}
AppPublisher=Vocea
AppPublisherURL=https://kopol.xyz
AppSupportURL=https://github.com/Kopolitoo/Vocea/issues
VersionInfoVersion={#AppVersion}
; Pour l'utilisateur seul, sans droits d'administrateur : {autopf} = %LOCALAPPDATA%\Programs.
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={autopf}\Vocea
; Le moins de pages possible (chaque clic coûte un effort au regard) : ni dossier, ni
; dossier du menu Démarrer à choisir ; la seule page avant la copie est celle des cases
; (bureau, démarrage de Windows), dont le bouton devient « Installer ».
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
ShowLanguageDialog=no
; Vocea est fermé par le [Code] ci-dessous, sans demander.
CloseApplications=no
WizardStyle=modern
SetupIconFile={#Source}\vocea.ico
UninstallDisplayIcon={app}\Vocea.exe
UninstallDisplayName=Vocea
; Python, les modules (bibliothèques NVIDIA comprises) et les modèles, téléchargés après la
; copie : environ 6 Go en tout.
ExtraDiskSpaceRequired=6442450944
OutputDir={#OutputFolder}
OutputBaseFilename=Vocea-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[CustomMessages]
fr.Environnement=Téléchargement de Python et des modules de Vocea (plusieurs minutes, environ 2 Go)…
fr.EnvironnementRate=L'installation de Python et des modules de Vocea n'a pas réussi (connexion Internet ?).%n%nLe détail est dans %1.%n%nPour réessayer : menu Démarrer > Vocea - outils > Réparer l'installation de Vocea.
fr.Demarrage=Démarrer Vocea avec Windows
fr.Autres=Autres options :
fr.Journal=Vocea avec le journal
fr.Reparer=Réparer l'installation de Vocea
fr.Micros=Lister les micros
fr.Acces=Assistant d'accessibilité : cliquer à la voix dans Windows Hello, le contrôle de compte et les programmes administrateur (Windows demandera votre accord)
fr.AccesEnCours=Installation de l'assistant d'accessibilité (répondez Oui à la question de Windows)…
fr.AccesRate=L'assistant d'accessibilité n'a pas pu être installé (question de Windows refusée ?). Vocea marche sans lui, mais ne peut pas cliquer dans Windows Hello ni le contrôle de compte.%n%nPour réessayer : relancer cette installation.

[Tasks]
; Raccourci sur le bureau, coché (la case garde le dernier choix lors d'une mise à jour).
Name: "bureau"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
; Démarrage avec Windows : décoché, c'est à l'utilisateur de le choisir.
Name: "demarrage"; Description: "{cm:Demarrage}"; GroupDescription: "{cm:Autres}"; Flags: unchecked
; L'assistant UIAccess (outils\acces) : coché. Installé dans Program Files\Vocea avec l'accord
; de Windows (contrôle de compte), seulement s'il manque, a changé ou obéit à un autre dossier.
Name: "acces"; Description: "{cm:Acces}"; GroupDescription: "{cm:Autres}"

[InstallDelete]
; Le code : vidé avant la copie, pour qu'aucun ancien fichier ne reste.
Type: filesandordirs; Name: "{app}\vocea"

[Files]
; Le programme. Uniquement des fichiers suivis par git : la copie du dépôt faite sur GitHub
; ne contient aucun fichier personnel (voir .gitignore).
Source: "{#Source}\vocea\*.py"; DestDir: "{app}\vocea"; Flags: ignoreversion
Source: "{#Source}\outils\lanceur\*"; DestDir: "{app}\outils\lanceur"; Flags: ignoreversion
Source: "{#Source}\outils\acces\*"; DestDir: "{app}\outils\acces"; Flags: ignoreversion
Source: "{#Source}\outils\uv\uv.exe"; DestDir: "{app}\outils\uv"; Flags: ignoreversion
Source: "{#Source}\graphisme\*.png"; DestDir: "{app}\graphisme"; Flags: ignoreversion
Source: "{#Source}\graphisme\logo.svg"; DestDir: "{app}\graphisme"; Flags: ignoreversion
Source: "{#Source}\macros\pixel_*.json"; DestDir: "{app}\macros"; Flags: ignoreversion
; Les fichiers de référence de config\ (jamais modifiés par Vocea) ; les fichiers personnels
; (reglages_perso.yaml, commandes.yaml, vocabulaire…) sont créés par Vocea et restent.
Source: "{#Source}\config\reglages.yaml"; DestDir: "{app}\config"; Flags: ignoreversion
Source: "{#Source}\config\commandes_vocea.yaml"; DestDir: "{app}\config"; Flags: ignoreversion
Source: "{#Source}\config\lecture.txt"; DestDir: "{app}\config"; Flags: ignoreversion
Source: "{#Source}\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\installer.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\lancer.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\lancer_console.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\lister_micros.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\vocea.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\Vocea.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Source}\README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; Vocea.exe (outils\lanceur) lance « pythonw -m vocea » comme lancer.bat, sans fenêtre noire ;
; grâce à lui, Windows affiche « Vocea » et son icône (et non « pythonw ») dans le menu Démarrer
; et dans les applications au démarrage.
Name: "{autoprograms}\Vocea"; Filename: "{app}\Vocea.exe"; WorkingDir: "{app}"; IconFilename: "{app}\vocea.ico"
Name: "{autodesktop}\Vocea"; Filename: "{app}\Vocea.exe"; WorkingDir: "{app}"; IconFilename: "{app}\vocea.ico"; Tasks: bureau
Name: "{userstartup}\Vocea"; Filename: "{app}\Vocea.exe"; WorkingDir: "{app}"; IconFilename: "{app}\vocea.ico"; Tasks: demarrage
; Les outils, dans un dossier à part du menu Démarrer.
Name: "{autoprograms}\Vocea - outils\{cm:Journal}"; Filename: "{app}\lancer_console.bat"; WorkingDir: "{app}"; IconFilename: "{app}\vocea.ico"
Name: "{autoprograms}\Vocea - outils\{cm:Micros}"; Filename: "{app}\lister_micros.bat"; WorkingDir: "{app}"; IconFilename: "{app}\vocea.ico"
Name: "{autoprograms}\Vocea - outils\{cm:Reparer}"; Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer.ps1"""; WorkingDir: "{app}"; IconFilename: "{app}\vocea.ico"

[Run]
; Dernière page : « Exécuter Vocea » (coché), seulement si Python et les modules sont là.
Filename: "{app}\Vocea.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,Vocea}"; Flags: nowait postinstall skipifsilent; Check: EnvironnementPret

[UninstallDelete]
; Ce qui a été téléchargé ou fabriqué après la copie (plusieurs Go). Les fichiers personnels
; restent : config\ (hors référence), data\, logs\vocea.log, macros enregistrées.
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\.python"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\vocea"
Type: files; Name: "{app}\logs\installation.log"
Type: dirifempty; Name: "{app}\logs"
Type: dirifempty; Name: "{app}\config"
Type: dirifempty; Name: "{app}\macros"
Type: dirifempty; Name: "{app}\outils\uv"
Type: dirifempty; Name: "{app}\outils\acces"
Type: dirifempty; Name: "{app}\outils\lanceur"
Type: dirifempty; Name: "{app}\outils"
Type: dirifempty; Name: "{app}"

[Code]
var
  EnvironnementOk: Boolean;

// Le PowerShell 64 bits de Windows ({sysnative} : l'installateur est un programme 32 bits).
function PowerShell: String;
begin
  if IsWin64 then
    Result := ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe')
  else
    Result := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
end;

// Ferme chaque Vocea lancé depuis ce dossier (le lanceur pythonw.exe du .venv et le Python
// de .python) : on ne peut pas remplacer les fichiers d'un programme en marche. Un Vocea
// lancé depuis un autre dossier n'est pas touché.
procedure FermerVocea;
var
  Dossier, Commande: String;
  ResultCode: Integer;
begin
  Dossier := AddBackslash(ExpandConstant('{app}'));
  StringChangeEx(Dossier, '''', '''''', True);
  Commande := '-NoProfile -Command "$d = ''' + Dossier + '''; '
    + 'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($d, [StringComparison]::OrdinalIgnoreCase) } | '
    + 'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  if Exec(PowerShell, Commande, '', SW_HIDE, ewWaitUntilTerminated, ResultCode) then
    Sleep(1000);
end;

// Lance installer.ps1 dans une fenêtre visible (on y voit l'avancement du téléchargement).
procedure InstallerEnvironnement;
var
  ResultCode: Integer;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('Environnement');
  WizardForm.ProgressGauge.Style := npbstMarquee;
  EnvironnementOk := Exec(PowerShell,
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\installer.ps1') + '" -SansPause',
    ExpandConstant('{app}'), SW_SHOWNORMAL, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0);
  WizardForm.ProgressGauge.Style := npbstNormal;
  if not EnvironnementOk then
    SuppressibleMsgBox(FmtMessage(CustomMessage('EnvironnementRate'), [ExpandConstant('{app}\logs\installation.log')]),
      mbError, MB_OK, IDOK);
end;

// Installe l'assistant d'accessibilité (outils\acces\installer.ps1 -SiBesoin). Le script demande
// lui-même les droits d'administrateur (question du contrôle de compte), seulement si besoin.
procedure InstallerAssistant;
var
  ResultCode: Integer;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('AccesEnCours');
  if not (Exec(PowerShell,
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\outils\acces\installer.ps1') + '" -SiBesoin',
    ExpandConstant('{app}\outils\acces'), SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 0)) then
    SuppressibleMsgBox(CustomMessage('AccesRate'), mbError, MB_OK, IDOK);
end;

// Vrai si l'assistant installé dans Program Files\Vocea obéit à ce dossier-ci.
function AssistantDeCeDossier: Boolean;
var
  Contenu: AnsiString;
begin
  Result := LoadStringFromFile(ExpandConstant('{commonpf64}\Vocea\autorise.txt'), Contenu)
    and (Pos(Uppercase(ExpandConstant('{app}')), Uppercase(String(Contenu))) > 0);
end;

// Désinstallation : retire l'assistant (avec l'accord de Windows) s'il obéit à ce dossier.
procedure RetirerAssistant;
var
  ResultCode: Integer;
begin
  if AssistantDeCeDossier then
    ShellExec('runas', PowerShell,
      '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\outils\acces\desinstaller_admin.ps1') + '"',
      '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function EnvironnementPret: Boolean;
begin
  Result := EnvironnementOk and FileExists(ExpandConstant('{app}\.venv\Scripts\pythonw.exe'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  FermerVocea;
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    InstallerEnvironnement;
    if WizardIsTaskSelected('acces') then
      InstallerAssistant;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // Avant que les fichiers soient retirés (le script est encore là).
  if CurUninstallStep = usUninstall then
    RetirerAssistant;
end;

function InitializeUninstall: Boolean;
begin
  FermerVocea;
  Result := True;
end;
