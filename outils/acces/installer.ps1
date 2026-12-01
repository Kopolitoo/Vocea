# Installe (ou réinstalle) l'assistant d'accessibilité VoceaAcces, qui permet à Vocea de
# cliquer dans Windows Hello, le contrôle de compte et les programmes lancés en administrateur
# (installateurs : « cliquer suivant »).
#   1. compile VoceaAcces.exe ;
#   2. crée un certificat local (clé non exportable) et signe l'assistant ;
#   3. en administrateur : copie dans Program Files\Vocea, fait confiance au certificat ;
#   4. supprime la clé privée : plus rien ne peut être signé avec ce certificat.
# Désinstaller : desinstaller_admin.ps1 (en administrateur).
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$vocea = (Resolve-Path "$here\..\..").Path.TrimEnd("\")       # dossier de Vocea (seul appelant accepté)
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
     "-Cer `"$build\VoceaAcces.cer`" -Autorise `"$vocea`" -Journal `"$journal`""
$p = Start-Process powershell -Verb RunAs -ArgumentList $a -PassThru -WindowStyle Hidden
if (-not $p.WaitForExit(120000)) { throw "L'installation administrateur ne s'est pas terminée" }
Get-Content $journal -Encoding utf8

# la clé privée n'est plus utile : on la supprime (les anciens certificats aussi)
Get-ChildItem Cert:\CurrentUser\My | Where-Object Subject -eq $subject |
    ForEach-Object { Remove-Item $_.PSPath -DeleteKey }    # -DeleteKey exige le chemin explicite
if (Get-ChildItem Cert:\CurrentUser\My | Where-Object Subject -eq $subject) { throw "Clé privée non supprimée" }
"Signature de l'assistant installé : " + (Get-AuthenticodeSignature "$env:ProgramFiles\Vocea\VoceaAcces.exe").Status
