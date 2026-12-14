# Fabrique l'installateur Vocea-<version>-setup.exe avec Inno Setup (installation\Vocea.iss).
#
#   pwsh installation/fabriquer.ps1 <version> <dossier de destination>
#
# À lancer dans une copie propre du dépôt (celle de GitHub : aucun fichier personnel).
# Compile le lanceur Vocea.exe (outils\lanceur). Télécharge uv (version fixe, empreinte SHA-256 vérifiée) dans outils\uv, puis installe
# Inno Setup sur la machine GitHub s'il n'y est pas (avec Chocolatey, version fixe).
# Utilisé par .github/workflows/installateur.yml.

param(
    [Parameter(Mandatory = $true)][string]$Version,
    [Parameter(Mandatory = $true)][string]$Destination
)

$ErrorActionPreference = 'Stop'
$racine = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path

# uv : installe Python 3.12 et les modules chez l'utilisateur (licence MIT ou Apache 2.0).
$uvVersion = '0.13.15'
$uvEmpreinte = 'acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c'
$uvDossier = Join-Path $racine 'outils\uv'
New-Item -ItemType Directory -Force $uvDossier | Out-Null
$zip = Join-Path $env:RUNNER_TEMP 'uv.zip'
if (-not $env:RUNNER_TEMP) { $zip = Join-Path ([IO.Path]::GetTempPath()) 'uv.zip' }
Invoke-WebRequest "https://github.com/astral-sh/uv/releases/download/$uvVersion/uv-x86_64-pc-windows-msvc.zip" -OutFile $zip -UseBasicParsing
$empreinte = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
if ($empreinte -ne $uvEmpreinte) { Write-Host "::error::Empreinte de uv inattendue : $empreinte"; exit 1 }
Expand-Archive $zip -DestinationPath $uvDossier -Force
Remove-Item (Join-Path $uvDossier 'uvx.exe'), (Join-Path $uvDossier 'uvw.exe') -ErrorAction SilentlyContinue

# Le lanceur Vocea.exe (nom et icône de Vocea dans Windows), à la racine de la copie.
& (Join-Path $racine 'outils\lanceur\compiler.ps1') -Version $Version -Sortie $racine
if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $racine 'Vocea.exe'))) { Write-Host '::error::Le lanceur Vocea.exe n''a pas pu être compilé.'; exit 1 }

$iscc = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
if (-not (Test-Path $iscc)) {
    Write-Host 'Installation de Inno Setup...'
    choco install innosetup --version=6.4.3 --yes --no-progress
    if ($LASTEXITCODE -ne 0) { Write-Host '::error::Inno Setup n''a pas pu être installé.'; exit 1 }
}
if (-not (Test-Path $iscc)) { Write-Host "::error::ISCC.exe introuvable : $iscc"; exit 1 }

New-Item -ItemType Directory -Force $Destination | Out-Null
$destinationComplete = (Resolve-Path $Destination).Path.TrimEnd('\')

& $iscc "/DAppVersion=$Version" "/DSource=$racine" "/DOutputFolder=$destinationComplete" (Join-Path $racine 'installation\Vocea.iss')
if ($LASTEXITCODE -ne 0) { Write-Host '::error::Inno Setup n''a pas pu fabriquer l''installateur.'; exit 1 }

$setup = Join-Path $destinationComplete "Vocea-$Version-setup.exe"
if (-not (Test-Path $setup)) { Write-Host "::error::Installateur introuvable : $setup"; exit 1 }
Write-Host "OK : installateur prêt : $setup ($([math]::Round((Get-Item $setup).Length / 1MB, 1)) Mo)"
