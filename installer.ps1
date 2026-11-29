# Installe (ou réinstalle) l'environnement de Vocea : Python 3.12, dépendances, modèles.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    $uv = "$env:APPDATA\Python\Python315\Scripts\uv.exe"
    if (-not (Test-Path $uv)) { python -m pip install --user uv; }
} else { $uv = "uv" }

$env:UV_PYTHON_INSTALL_DIR = "$PSScriptRoot\.python"
& $uv python install 3.12
if (-not (Test-Path .venv)) { & $uv venv .venv --python 3.12 }
& $uv pip install --python .venv\Scripts\python.exe -r requirements.txt

$vosk = "models\vosk-model-small-fr-0.22"
if (-not (Test-Path $vosk)) {
    New-Item -ItemType Directory -Force models | Out-Null
    Invoke-WebRequest https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip -OutFile models\vosk.zip -UseBasicParsing
    Expand-Archive models\vosk.zip -DestinationPath models -Force
    Remove-Item models\vosk.zip
}
# Le modèle Whisper est téléchargé automatiquement au premier lancement.
Write-Host "Installation terminée. Lancez lancer.bat"
