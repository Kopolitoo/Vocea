# À lancer EN ADMINISTRATEUR (Windows demande votre accord).
# Installe l'assistant signé dans Program Files\Vocea et fait confiance à son certificat local.
param(
    [Parameter(Mandatory)] [string]$Exe,        # VoceaAcces.exe signé
    [Parameter(Mandatory)] [string]$Cer,        # partie publique du certificat (.cer)
    [Parameter(Mandatory)] [string]$Autorise,   # dossier de Vocea (seul appelant accepté)
    [Parameter(Mandatory)] [string]$Journal,
    [string]$Empreinte = ""                     # empreinte des sources (voir installer.ps1 -SiBesoin)
)
$ErrorActionPreference = "Stop"
function J($m) { Add-Content -Path $Journal -Value ("{0:HH:mm:ss}  {1}" -f (Get-Date), $m) -Encoding utf8 }
try {
    $dest = Join-Path $env:ProgramFiles "Vocea"
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item $Exe (Join-Path $dest "VoceaAcces.exe") -Force
    Set-Content -Path (Join-Path $dest "autorise.txt") -Value $Autorise -Encoding utf8
    J "copié dans $dest (autorisé : $Autorise)"
    if ($Empreinte) { Set-Content -Path (Join-Path $dest "source.txt") -Value $Empreinte -Encoding utf8 }
    $new = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 $Cer
    foreach ($store in "Root", "TrustedPublisher") {
        # les certificats des installations précédentes ne servent plus : on les retire
        Get-ChildItem "Cert:\LocalMachine\$store" |
            Where-Object { $_.Subject -eq $new.Subject -and $_.Thumbprint -ne $new.Thumbprint } |
            ForEach-Object { Remove-Item $_.PSPath; J "ancien certificat retiré de LocalMachine\$store : $($_.Thumbprint)" }
        Import-Certificate -FilePath $Cer -CertStoreLocation "Cert:\LocalMachine\$store" | Out-Null
        J "certificat ajouté à LocalMachine\$store"
    }
    $s = Get-AuthenticodeSignature (Join-Path $dest "VoceaAcces.exe")
    J "signature : $($s.Status)"
    J "TERMINÉ"
} catch {
    J "ERREUR : $($_.Exception.Message)"
    exit 1
}
