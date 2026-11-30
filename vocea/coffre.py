"""Secrets (mots de passe, numéros de carte…) : rangés dans le coffre de Windows
(Gestionnaire d'identification, chiffré avec votre session), jamais dans les fichiers de Vocea,
le journal ni la vignette. Avant de taper un secret, Windows Hello vérifie que c'est bien vous.

Aucune dépendance : ctypes (advapi32) pour le coffre, PowerShell (API WinRT
UserConsentVerifier) pour Windows Hello.
"""
from __future__ import annotations

import base64
import ctypes
import logging
import os
import subprocess
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)

PREFIX = "Vocea/"
CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2      # reste sur ce PC (pas synchronisé avec le compte Microsoft)
ERROR_NOT_FOUND = 1168


class _CREDENTIAL(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


_PCRED = ctypes.POINTER(_CREDENTIAL)
_adv = ctypes.WinDLL("advapi32", use_last_error=True)
_adv.CredWriteW.argtypes = [_PCRED, wintypes.DWORD]
_adv.CredWriteW.restype = wintypes.BOOL
_adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(_PCRED)]
_adv.CredReadW.restype = wintypes.BOOL
_adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_adv.CredDeleteW.restype = wintypes.BOOL
_adv.CredEnumerateW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                ctypes.POINTER(ctypes.POINTER(_PCRED))]
_adv.CredEnumerateW.restype = wintypes.BOOL
_adv.CredFree.argtypes = [ctypes.c_void_p]


def _target(name: str) -> str:
    name = " ".join(str(name).split())
    if not name:
        raise ValueError("nom de secret vide")
    return PREFIX + name


def save(name: str, value: str) -> None:
    """Range (ou remplace) le secret `name` dans le coffre de Windows."""
    if not value:
        raise ValueError("secret vide")
    blob = value.encode("utf-16-le")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    cred = _CREDENTIAL(Type=CRED_TYPE_GENERIC, TargetName=_target(name), CredentialBlobSize=len(blob),
                       CredentialBlob=ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)),
                       Persist=CRED_PERSIST_LOCAL_MACHINE, UserName="Vocea",
                       Comment="Secret tapé par Vocea après Windows Hello")
    try:
        if not _adv.CredWriteW(ctypes.byref(cred), 0):
            raise OSError(ctypes.get_last_error(), "CredWrite a échoué")
    finally:
        ctypes.memset(buf, 0, len(blob))


def read(name: str) -> str | None:
    """Le secret, ou None s'il n'existe pas. Ne jamais l'écrire dans le journal."""
    p = _PCRED()
    if not _adv.CredReadW(_target(name), CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
        if ctypes.get_last_error() == ERROR_NOT_FOUND:
            return None
        raise OSError(ctypes.get_last_error(), "CredRead a échoué")
    try:
        c = p.contents
        return ctypes.string_at(c.CredentialBlob, c.CredentialBlobSize).decode("utf-16-le")
    finally:
        _adv.CredFree(p)


def exists(name: str) -> bool:
    try:
        return read(name) is not None
    except (OSError, ValueError):
        return False


def delete(name: str) -> bool:
    return bool(_adv.CredDeleteW(_target(name), CRED_TYPE_GENERIC, 0))


def names() -> list[str]:
    count, arr = wintypes.DWORD(), ctypes.POINTER(_PCRED)()
    if not _adv.CredEnumerateW(PREFIX + "*", 0, ctypes.byref(count), ctypes.byref(arr)):
        return []
    try:
        return sorted(arr[i].contents.TargetName[len(PREFIX):] for i in range(count.value))
    finally:
        _adv.CredFree(arr)


# ------------------------------------------------------------------- Windows Hello
_HELLO_PS = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Security.Credentials.UI.UserConsentVerifier, Windows.Security.Credentials.UI, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 2 -and
  $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' -and
  $_.GetParameters()[1].ParameterType.Name -eq 'CancellationToken' })[0]
function Wait-Op($op, $type, $ms) {
  # le jeton d'annulation annule la demande Windows elle-même : sa fenêtre se ferme
  $cts = New-Object System.Threading.CancellationTokenSource
  $cts.CancelAfter([int]$ms)
  $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op, $cts.Token))
  try { $t.Wait() | Out-Null } catch { return 'Timeout' }
  if ($t.IsCanceled) { return 'Timeout' }
  $t.Result
}
$V = [Windows.Security.Credentials.UI.UserConsentVerifier]
$a = Wait-Op ($V::CheckAvailabilityAsync()) ([Windows.Security.Credentials.UI.UserConsentVerifierAvailability]) 10000
if ($a.ToString() -ne 'Available') { [Console]::Out.Write('Indisponible:' + $a); exit }
$r = Wait-Op ($V::RequestVerificationAsync($env:VOCEA_HELLO_MESSAGE)) ([Windows.Security.Credentials.UI.UserConsentVerificationResult]) ([int]$env:VOCEA_HELLO_MS)
[Console]::Out.Write($r.ToString())
"""


_hello_lock = threading.Lock()


def verify(message: str, timeout: float = 60) -> tuple[bool, str]:
    """Demande Windows Hello (visage, empreinte ou code PIN). Renvoie (vérifié, raison).
    Une seule demande à la fois : les demandes empilées bloquent la caméra."""
    if not _hello_lock.acquire(blocking=False):
        return False, "une vérification est déjà en cours"
    try:
        return _verify(message, timeout)
    finally:
        _hello_lock.release()


def _verify(message: str, timeout: float) -> tuple[bool, str]:
    env = dict(os.environ, VOCEA_HELLO_MESSAGE=message, VOCEA_HELLO_MS=str(int(timeout * 1000)))
    timeout += 20                          # marge pour le démarrage de PowerShell et l'annulation
    encoded = base64.b64encode(_HELLO_PS.encode("utf-16-le")).decode("ascii")
    try:
        ctypes.windll.user32.AllowSetForegroundWindow(-1)    # la fenêtre de Windows Hello peut passer devant
    except Exception:
        pass
    try:
        out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                              "-EncodedCommand", encoded], capture_output=True, text=True, timeout=timeout,
                             encoding="utf-8", errors="replace",
                             env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return False, "délai dépassé"
    except OSError as ex:
        return False, f"PowerShell indisponible ({ex})"
    result = (out.stdout or "").strip()
    if result == "Verified":
        return True, "vérifié"
    reasons = {"Canceled": "annulé", "Timeout": "délai dépassé", "RetriesExhausted": "trop d'essais", "DeviceBusy": "caméra occupée",
               "DeviceNotPresent": "aucun appareil Windows Hello", "NotConfiguredForUser": "Windows Hello non configuré",
               "DisabledByPolicy": "désactivé par une stratégie"}
    if not result:
        log.warning("Windows Hello : pas de réponse (%s)", (out.stderr or "").strip()[:300])
        return False, "pas de réponse"
    return False, reasons.get(result, result)
