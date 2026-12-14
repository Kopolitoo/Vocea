# Installe (ou réinstalle) l'assistant d'accessibilité VoceaAcces, qui permet à Vocea de
# cliquer dans Windows Hello, le contrôle de compte et les programmes lancés en administrateur
# (installateurs : « cliquer suivant »).
#   1. compile VoceaAcces.exe ;
#   2. crée un certificat local (clé non exportable) et signe l'assistant ;
#   3. en administrateur : copie dans Program Files\Vocea, fait confiance au certificat ;
#   4. supprime la clé privée : plus rien ne peut être signé avec ce certificat.
# Désinstaller : desinstaller_admin.ps1 (en administrateur).
#
# -SiBesoin (utilisé par l'installateur de Vocea) : ne fait rien si l'assistant installé vient
# déjà de ces sources et obéit déjà à ce dossier (pas de question du contrôle de compte).
param([switch]$SiBesoin)
$ErrorActionPreference = "Stop"
# Lancé depuis PowerShell 7, Windows PowerShell hérite de son PSModulePath et charge alors des
# modules de PowerShell 7 qui ne marchent pas ici (lecteur Cert: absent…) : chemins d'origine.
if ($PSVersionTable.PSEdition -eq 'Desktop') {
    $env:PSModulePath = @("$env:USERPROFILE\Documents\WindowsPowerShell\Modules", "$env:ProgramFiles\WindowsPowerShell\Modules",
        "$env:WINDIR\system32\WindowsPowerShell\v1.0\Modules") -join ';'
    Import-Module Microsoft.PowerShell.Security -Force -ErrorAction SilentlyContinue
}
$here = $PSScriptRoot
$vocea = (Resolve-Path "$here\..\..").Path.TrimEnd("\")       # dossier de Vocea (seul appelant accepté)
if ($SiBesoin) {
    # Lancé par l'installateur, sans fenêtre : le détail va dans logs\assistant.log.
    New-Item -ItemType Directory -Force "$vocea\logs" | Out-Null
    Start-Transcript -Path "$vocea\logs\assistant.log" -Force | Out-Null
}
$installe = Join-Path $env:ProgramFiles "Vocea"
$sha = [System.Security.Cryptography.SHA256]::Create()
$octets = [IO.File]::ReadAllBytes("$here\VoceaAcces.cs") + [IO.File]::ReadAllBytes("$here\VoceaAcces.manifest")
$empreinte = -join ($sha.ComputeHash($octets) | ForEach-Object { $_.ToString("x2") })
if ($SiBesoin -and (Test-Path "$installe\VoceaAcces.exe") -and (Test-Path "$installe\autorise.txt") -and (Test-Path "$installe\source.txt")) {
    $autoriseActuel = (Get-Content "$installe\autorise.txt" -Raw).Trim()
    $sourceActuelle = (Get-Content "$installe\source.txt" -Raw).Trim()
    if ($autoriseActuel -eq $vocea -and $sourceActuelle -eq $empreinte) {
        "Assistant d'accessibilité déjà à jour pour $vocea"
        exit 0
    }
}
$build = "$here\build"
& "$here\compiler.ps1"

$subject = "CN=Vocea Acces (certificat local)"
$cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $subject -CertStoreLocation Cert:\CurrentUser\My `
    -KeyExportPolicy NonExportable -KeyUsage DigitalSignature -NotAfter (Get-Date).AddYears(10)
Export-Certificate -Cert $cert -FilePath "$build\VoceaAcces.cer" -Type CERT | Out-Null
Set-AuthenticodeSignature -FilePath "$build\VoceaAcces.exe" -Certificate $cert -HashAlgorithm SHA256 | Out-Null

$journal = "$build\installation.log"
if (Test-Path $journal) { Remove-Item $journal }
# attention : pas de « \ » juste avant un guillemet (il l'échapperait)
$a = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$here\installer_admin.ps1`" -Exe `"$build\VoceaAcces.exe`" " +
     "-Cer `"$build\VoceaAcces.cer`" -Autorise `"$vocea`" -Journal `"$journal`" -Empreinte $empreinte"
$p = Start-Process powershell -Verb RunAs -ArgumentList $a -PassThru -WindowStyle Hidden
if (-not $p.WaitForExit(120000)) { throw "L'installation administrateur ne s'est pas terminée" }
Get-Content $journal -Encoding utf8
if (-not (Select-String -Path $journal -Pattern 'TERMINÉ' -Quiet -Encoding utf8)) { throw "L'installation administrateur n'a pas abouti (voir $journal)" }

# la clé privée n'est plus utile : on la supprime (les anciens certificats aussi)
Get-ChildItem Cert:\CurrentUser\My | Where-Object Subject -eq $subject |
    ForEach-Object { Remove-Item $_.PSPath -DeleteKey }    # -DeleteKey exige le chemin explicite
if (Get-ChildItem Cert:\CurrentUser\My | Where-Object Subject -eq $subject) { throw "Clé privée non supprimée" }
"Signature de l'assistant installé : " + (Get-AuthenticodeSignature "$env:ProgramFiles\Vocea\VoceaAcces.exe").Status
