"""Appel de l'assistant UIAccess « VoceaAcces.exe » (Program Files\\Vocea) : il sait cliquer dans
les fenêtres de sécurité de Windows (Windows Hello, contrôle de compte) et celles des programmes
lancés en administrateur (installateurs), ce que Vocea lui-même ne peut pas faire.

Windows n'accorde ce statut qu'au lancement par le Shell (ShellExecute), d'où ctypes ici."""
from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger(__name__)

HELPER = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Vocea" / "VoceaAcces.exe"
RESULTS = {0: "cliqué", 2: "bouton introuvable", 3: "fenêtre non autorisée pour l'assistant",
           4: "demande refusée par l'assistant", 5: "erreur de l'assistant", 6: "usage incorrect"}


class _SEI(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def available() -> bool:
    return HELPER.exists()


def click(name: str, timeout_ms: int = 8000) -> tuple[bool, str]:
    """Demande à l'assistant de cliquer le bouton `name` de la fenêtre active (sécurité ou administrateur)."""
    if not available():
        return False, "assistant d'accessibilité non installé"
    arg = '"' + name.replace('"', "") + '"'
    sei = _SEI(cbSize=ctypes.sizeof(_SEI), fMask=0x40 | 0x8000,   # NOCLOSEPROCESS | NO_CONSOLE
               lpVerb="open", lpFile=str(HELPER), lpParameters=f"clic {arg}", nShow=0)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei)) or not sei.hProcess:
        return False, f"assistant non lancé (erreur {ctypes.get_last_error() or ctypes.GetLastError()})"
    k32 = ctypes.windll.kernel32
    try:
        if k32.WaitForSingleObject(sei.hProcess, timeout_ms) != 0:
            return False, "l'assistant ne répond pas"
        code = wintypes.DWORD()
        k32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
    finally:
        k32.CloseHandle(sei.hProcess)
    return code.value == 0, RESULTS.get(code.value, f"code {code.value}")
