# Installe (ou réinstalle) l'environnement de Vocea : Python 3.12, dépendances, modèle Vosk.
#
# Lancé à la main (clic droit → Exécuter avec PowerShell) ou par l'installateur
# Vocea-<version>-setup.exe (avec -SansPause). Le journal de l'installation va dans
# logs\installation.log. Code de sortie : 0 si tout s'est bien passé, 1 sinon.
param([switch]$SansPause)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null
Start-Transcript -Path logs\installation.log -Force | Out-Null

try {
    # uv installe Python et les dépendances. L'installateur le fournit dans outils\uv ;
    # sinon celui du PATH, sinon une installation par pip.
    $uv = "$PSScriptRoot\outils\uv\uv.exe"
    if (-not (Test-Path $uv)) {
        if (Get-Command uv -ErrorAction SilentlyContinue) { $uv = "uv" }
        else {
            $uv = "$env:APPDATA\Python\Python315\Scripts\uv.exe"
            if (-not (Test-Path $uv)) { python -m pip install --user uv }
        }
    }

    Write-Host "Vocea : installation de Python 3.12 et des modules (plusieurs minutes, environ 2 Go à télécharger)..."
    $env:UV_PYTHON_INSTALL_DIR = "$PSScriptRoot\.python"
    # Mise à jour : si le Python de .venv marche déjà, on le garde. Réinstaller Python
    # recréerait le lien « cpython-3.12-… » de .python, ce que Windows 11 refuse quand le
    # lien existe déjà (« point de montage non approuvé », erreur 448).
    $pythonOk = $false
    if (Test-Path .venv\Scripts\python.exe) {
        & .venv\Scripts\python.exe -c "import sys" 2>$null
        $pythonOk = ($LASTEXITCODE -eq 0)
    }
    if (-not $pythonOk) {
        & $uv python install 3.12
        if ($LASTEXITCODE -ne 0) { throw "Python 3.12 n'a pas pu être installé." }
        & $uv venv .venv --python 3.12 --clear
        if ($LASTEXITCODE -ne 0) { throw "L'environnement .venv n'a pas pu être créé." }
    } else {
        Write-Host "Python 3.12 déjà installé : gardé."
    }
    & $uv pip install --python .venv\Scripts\python.exe -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Les modules de requirements.txt n'ont pas pu être installés." }

    $vosk = "models\vosk-model-small-fr-0.22"
    if (-not (Test-Path $vosk)) {
        Write-Host "Vocea : téléchargement du modèle Vosk (environ 40 Mo)..."
        New-Item -ItemType Directory -Force models | Out-Null
        Invoke-WebRequest https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip -OutFile models\vosk.zip -UseBasicParsing
        # .NET plutôt qu'Expand-Archive : lancé depuis PowerShell 7, Windows PowerShell peut
        # charger le module Archive de PowerShell 7 et Expand-Archive échoue alors.
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [System.IO.Compression.ZipFile]::ExtractToDirectory("$PSScriptRoot\models\vosk.zip", "$PSScriptRoot\models")
        Remove-Item models\vosk.zip
    }
    # Le modèle Whisper est téléchargé automatiquement au premier lancement.
    Write-Host "Installation terminée. Lancez lancer.bat"
    $code = 0
}
catch {
    Write-Host "ERREUR : $($_.Exception.Message)" -ForegroundColor Red
    $code = 1
}
finally {
    Stop-Transcript | Out-Null
}

if (-not $SansPause) { Read-Host "Appuyez sur Entrée pour fermer" | Out-Null }
exit $code
