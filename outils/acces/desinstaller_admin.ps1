# À lancer EN ADMINISTRATEUR : retire l'assistant VoceaAcces et son certificat local.
# Exemple : Start-Process powershell -Verb RunAs -ArgumentList '-ExecutionPolicy Bypass -File "<ce fichier>"'
$ErrorActionPreference = "Continue"
$dest = Join-Path $env:ProgramFiles "Vocea"
if (Test-Path $dest) { Remove-Item $dest -Recurse -Force; "Dossier retiré : $dest" }
foreach ($store in "Root", "TrustedPublisher") {
    Get-ChildItem "Cert:\LocalMachine\$store" | Where-Object Subject -eq "CN=Vocea Acces (certificat local)" |
        ForEach-Object { Remove-Item $_.PSPath; "Certificat retiré de LocalMachine\$store : $($_.Thumbprint)" }
}
Get-ChildItem Cert:\CurrentUser\My | Where-Object Subject -eq "CN=Vocea Acces (certificat local)" |
    ForEach-Object { Remove-Item $_.PSPath; "Certificat personnel retiré : $($_.Thumbprint)" }
