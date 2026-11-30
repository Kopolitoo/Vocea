# Compile VoceaAcces.exe avec le compilateur C# fourni avec Windows (.NET Framework 4).
# Résultat : outils\acces\build\VoceaAcces.exe (non signé ; voir signer_et_installer.ps1).
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$fw = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$wpf = "$fw\WPF"
New-Item -ItemType Directory -Force "$here\build" | Out-Null
& "$fw\csc.exe" /nologo /target:winexe /optimize+ /out:"$here\build\VoceaAcces.exe" `
    /win32manifest:"$here\VoceaAcces.manifest" `
    /r:"$wpf\UIAutomationClient.dll" /r:"$wpf\UIAutomationTypes.dll" /r:"$wpf\WindowsBase.dll" `
    "$here\VoceaAcces.cs"
if ($LASTEXITCODE -ne 0) { throw "Échec de la compilation" }
Write-Output "Compilé : $here\build\VoceaAcces.exe"
