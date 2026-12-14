"""Accès bas niveau à Windows : saisie clavier (SendInput), fenêtre active."""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = wintypes.WPARAM
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
MAGIC = 0x564F4958  # "VOIX" : marque nos propres événements


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
user32.VkKeyScanW.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.MapVirtualKeyW.restype = wintypes.UINT

EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5C, 0x5D, 0x6F, 0x90}

VK_NAMES: dict[str, int] = {
    "ctrl": 0x11, "control": 0x11, "controle": 0x11, "contrôle": 0x11,
    "alt": 0x12, "shift": 0x10, "maj": 0x10, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "entrée": 0x0D, "entree": 0x0D, "return": 0x0D,
    "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "échap": 0x1B, "echap": 0x1B,
    "space": 0x20, "espace": 0x20, "spc": 0x20,
    "backspace": 0x08, "bksp": 0x08, "bs": 0x08, "retour": 0x08,
    "delete": 0x2E, "del": 0x2E, "suppr": 0x2E, "insert": 0x2D, "ins": 0x2D, "inser": 0x2D,
    "home": 0x24, "début": 0x24, "debut": 0x24, "end": 0x23, "fin": 0x23,
    "pageup": 0x21, "pgup": 0x21, "pagedown": 0x22, "pgdn": 0x22,
    "up": 0x26, "haut": 0x26, "down": 0x28, "bas": 0x28,
    "left": 0x25, "gauche": 0x25, "right": 0x27, "droite": 0x27,
    "capslock": 0x14, "printscreen": 0x2C, "prtsc": 0x2C, "impr": 0x2C,
    "menu": 0x5D, "apps": 0x5D, "pause": 0x13,
    "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD,
    "playpause": 0xB3, "next": 0xB0, "prev": 0xB1, "stop": 0xB2,
    "plus": 0xBB, "moins": 0xBD, "minus": 0xBD,
}
for _i in range(1, 25):
    VK_NAMES[f"f{_i}"] = 0x70 + _i - 1
MODIFIERS = {0x10, 0x11, 0x12, 0x5B}


def _key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(wVk=vk, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=MAGIC)
    return inp


def _vk_event(vk: int, up: bool) -> INPUT:
    flags = KEYEVENTF_KEYUP if up else 0
    if vk in EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    return _key_input(vk=vk, scan=user32.MapVirtualKeyW(vk, 0), flags=flags)


def send(inputs: list[INPUT]) -> None:
    if not inputs:
        return
    for i in range(0, len(inputs), 200):
        part = inputs[i:i + 200]
        arr = (INPUT * len(part))(*part)
        user32.SendInput(len(part), arr, ctypes.sizeof(INPUT))
        if i + 200 < len(inputs):
            time.sleep(0.005)


def key_down(vk: int) -> None:
    send([_vk_event(vk, False)])


def key_up(vk: int) -> None:
    send([_vk_event(vk, True)])


def resolve_key(name: str) -> tuple[int, set[int]]:
    """Nom de touche -> (code VK, modificateurs nécessaires)."""
    n = name.strip()
    low = n.lower()
    if low in VK_NAMES:
        return VK_NAMES[low], set()
    if low.startswith("vk") and len(low) > 2:      # code brut : vk0xbe ou vk190
        return int(low[2:], 0), set()
    if len(n) == 1:
        c = n
        if "a" <= c.lower() <= "z":
            return ord(c.upper()), set()
        if "0" <= c <= "9":
            return ord(c), set()
        r = user32.VkKeyScanW(c)
        if r == -1:
            raise ValueError(f"Touche inconnue : {name!r}")
        vk, state = r & 0xFF, (r >> 8) & 0xFF
        mods = set()
        if state & 1:
            mods.add(0x10)
        if state & 2:
            mods.add(0x11)
        if state & 4:
            mods.add(0x12)
        return vk, mods
    raise ValueError(f"Touche inconnue : {name!r}")


def parse_combo(combo: str) -> tuple[list[int], int, int]:
    """'ctrl+shift+s*3' -> ([mods], vk, répétitions)."""
    combo = combo.strip()
    repeat = 1
    if "*" in combo[1:]:
        combo, _, r = combo.rpartition("*")
        repeat = max(1, int(r))
    # gère « ctrl++ » (touche plus)
    if combo.endswith("++"):
        parts = combo[:-2].split("+") + ["+"]
    else:
        parts = combo.split("+")
    parts = [p for p in parts if p != ""] or ["+"]
    mods: list[int] = []
    for p in parts[:-1]:
        vk, _ = resolve_key(p)
        mods.append(vk)
    vk, extra = resolve_key(parts[-1])
    for m in extra:
        if m not in mods:
            mods.append(m)
    return mods, vk, repeat


def press_combo(combo: str) -> None:
    """Joue une ou plusieurs combinaisons séparées par des espaces : 'ctrl+k ctrl+s'."""
    for c in combo.split():
        mods, vk, repeat = parse_combo(c)
        for _ in range(repeat):
            ev = [_vk_event(m, False) for m in mods]
            ev += [_vk_event(vk, False), _vk_event(vk, True)]
            ev += [_vk_event(m, True) for m in reversed(mods)]
            send(ev)


def type_unicode(text: str, newline_combo: str = "enter") -> None:
    """Tape le texte caractère par caractère en Unicode (indépendant du clavier)."""
    buf: list[INPUT] = []

    def flush():
        send(buf)
        buf.clear()

    for ch in text:
        if ch == "\r":
            continue
        if ch == "\n":
            flush()
            press_combo(newline_combo)
            continue
        if ch == "\t":
            buf += [_vk_event(0x09, False), _vk_event(0x09, True)]
            continue
        data = ch.encode("utf-16-le")
        for j in range(0, len(data), 2):
            code = int.from_bytes(data[j:j + 2], "little")
            buf.append(_key_input(scan=code, flags=KEYEVENTF_UNICODE))
            buf.append(_key_input(scan=code, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
    flush()


# -- presse-papiers -----------------------------------------------------------
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002
# formats qui ne sont pas des blocs mémoire (on ne sait pas les copier simplement)
_NON_HGLOBAL = {2, 3, 9, 14, 0x0080, 0x0081, 0x0082, 0x0083, 0x008E}
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = (ctypes.c_void_p,)
kernel32.GlobalUnlock.argtypes = (ctypes.c_void_p,)
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalSize.argtypes = (ctypes.c_void_p,)
kernel32.GlobalFree.argtypes = (ctypes.c_void_p,)
user32.OpenClipboard.argtypes = (wintypes.HWND,)
user32.SetClipboardData.restype = ctypes.c_void_p
user32.SetClipboardData.argtypes = (wintypes.UINT, ctypes.c_void_p)
user32.GetClipboardData.restype = ctypes.c_void_p
user32.GetClipboardData.argtypes = (wintypes.UINT,)
user32.EnumClipboardFormats.argtypes = (wintypes.UINT,)
user32.EnumClipboardFormats.restype = wintypes.UINT
user32.RegisterClipboardFormatW.argtypes = (wintypes.LPCWSTR,)
user32.RegisterClipboardFormatW.restype = wintypes.UINT


def _open_clipboard() -> bool:
    for _ in range(25):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.01)
    return False


def _hglobal(data: bytes) -> int:
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, max(len(data), 1))
    p = kernel32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    kernel32.GlobalUnlock(h)
    return h


def _set_private_flags() -> None:
    """Exclut le contenu de l'historique Win+V et de la synchronisation cloud."""
    zero = (0).to_bytes(4, "little")
    for name in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                 "CanUploadToCloudClipboard"):
        fmt = user32.RegisterClipboardFormatW(name)
        user32.SetClipboardData(fmt, _hglobal(zero))


def clipboard_save() -> list[tuple[int, bytes]] | None:
    """Copie de tout le contenu du presse-papiers (texte, images, fichiers…)."""
    if not _open_clipboard():
        return None
    saved = []
    try:
        fmt = user32.EnumClipboardFormats(0)
        while fmt:
            if fmt not in _NON_HGLOBAL:
                h = user32.GetClipboardData(fmt)
                if h:
                    size = kernel32.GlobalSize(h)
                    p = kernel32.GlobalLock(h)
                    if p and size:
                        saved.append((fmt, ctypes.string_at(p, size)))
                        kernel32.GlobalUnlock(h)
            fmt = user32.EnumClipboardFormats(fmt)
    finally:
        user32.CloseClipboard()
    return saved


def clipboard_restore(saved: list[tuple[int, bytes]]) -> None:
    if not _open_clipboard():
        return
    try:
        user32.EmptyClipboard()
        for fmt, data in saved:
            user32.SetClipboardData(fmt, _hglobal(data))
        _set_private_flags()  # déjà dans l'historique : ne pas l'y remettre
    finally:
        user32.CloseClipboard()


def clipboard_set_text(text: str, private: bool = True) -> bool:
    if not _open_clipboard():
        return False
    try:
        user32.EmptyClipboard()
        user32.SetClipboardData(CF_UNICODETEXT, _hglobal((text + "\0").encode("utf-16-le")))
        if private:
            _set_private_flags()
        return True
    finally:
        user32.CloseClipboard()


def clipboard_get_text() -> str | None:
    if not _open_clipboard():
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


# -- fenêtre active ---------------------------------------------------------
user32.GetForegroundWindow.restype = wintypes.HWND
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0


def window_exe(hwnd: int) -> str:
    if not hwnd:
        return ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    h = kernel32.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(h)


def set_dpi_aware() -> None:
    """Coordonnées en pixels réels (indispensable sur un écran 4K à 200 %)."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per-monitor v2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass


def system_scale() -> float:
    try:
        return user32.GetDpiForSystem() / 96.0
    except Exception:
        return 1.0


user32.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
user32.IsWindowVisible.argtypes = (wintypes.HWND,)
user32.IsIconic.argtypes = (wintypes.HWND,)
user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
_ENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
    return buf.value


def window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(wintypes.HWND(hwnd), buf, 512)
    return buf.value


def list_windows() -> list[dict]:
    """Fenêtres principales visibles, de la plus en avant à la plus en arrière."""
    out: list[dict] = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            out.append({"hwnd": hwnd, "classe": window_class(hwnd), "titre": window_title(hwnd),
                        "exe": window_exe(hwnd), "reduite": bool(user32.IsIconic(hwnd))})
        return True

    user32.EnumWindows(_ENUMPROC(cb), 0)
    return out


user32.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetWindow.restype = wintypes.HWND
user32.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.AllowSetForegroundWindow.argtypes = (wintypes.DWORD,)


def is_cloaked(hwnd: int) -> bool:
    """Fenêtre « visible » mais masquée par Windows (applis du Store en veille, autre bureau)."""
    val = wintypes.DWORD()
    try:
        ok = ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(val),
                                                        ctypes.sizeof(val)) == 0   # DWMWA_CLOAKED
    except Exception:
        return False
    return ok and val.value != 0


def main_windows() -> list[int]:
    """Fenêtres principales (visibles, avec un titre, sans propriétaire, pas des palettes),
    de la plus en avant à la plus en arrière."""
    out: list[int] = []

    def cb(hwnd, _):
        if (user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4)       # GW_OWNER
                and not user32.GetWindowLongW(hwnd, -20) & 0x80                 # WS_EX_TOOLWINDOW
                and window_title(hwnd) and not is_cloaked(hwnd)):
            out.append(hwnd)
        return True

    user32.EnumWindows(_ENUMPROC(cb), 0)
    return out


kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.GetApplicationUserModelId.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR)
_ENUMCHILD = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _pid_aumid(pid: int) -> str:
    h = kernel32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        n = wintypes.UINT(256)
        buf = ctypes.create_unicode_buffer(256)
        return buf.value if kernel32.GetApplicationUserModelId(h, ctypes.byref(n), buf) == 0 else ""
    finally:
        kernel32.CloseHandle(h)


def window_aumid(hwnd: int) -> str:
    """Identifiant d'application (AUMID) d'une application du Store (Claude, Bloc-notes,
    Calculatrice…) ; "" pour un programme classique."""
    pid = window_pid(hwnd)
    aumid = _pid_aumid(pid)
    if aumid or window_exe(hwnd) != "applicationframehost.exe":
        return aumid
    # application UWP : la fenêtre appartient à ApplicationFrameHost, l'appli est dans une fille
    found = []

    def cb(child, _):
        p = window_pid(child)
        if p != pid:
            found.append(_pid_aumid(p))
            return False
        return True

    user32.EnumChildWindows(wintypes.HWND(hwnd), _ENUMCHILD(cb), 0)
    return next((a for a in found if a), "")


advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD))


def process_elevated(pid: int) -> bool:
    """Programme lancé en administrateur ? Windows bloque alors les clics et la frappe de Vocea
    tant que sa fenêtre est au premier plan. Jeton illisible : on le suppose élevé."""
    if not pid or pid == os.getpid():
        return False
    h = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False                                    # processus système, protégé ou disparu
    try:
        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(h, 0x0008, ctypes.byref(token)):   # TOKEN_QUERY
            return True
        try:
            val, ret = wintypes.DWORD(), wintypes.DWORD()
            ok = advapi32.GetTokenInformation(token, 20, ctypes.byref(val), 4, ctypes.byref(ret))  # TokenElevation
            return bool(ok and val.value)
        finally:
            kernel32.CloseHandle(token)
    finally:
        kernel32.CloseHandle(h)


def foreground_elevated() -> bool:
    try:
        return process_elevated(window_pid(foreground_window()))
    except Exception:
        return False


def allow_foreground_any() -> None:
    """Autorise le programme qu'on va lancer à se mettre lui-même au premier plan."""
    user32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY


user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)


user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
WM_CLOSE = 0x0010


def close_window(hwnd: int) -> None:
    """Fermeture « propre » (comme la croix) : le programme peut proposer d'enregistrer."""
    user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)


def window_pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value


def close_application(hwnd: int) -> int:
    """Ferme toutes les fenêtres principales du programme de `hwnd`. Renvoie leur nombre."""
    pid = window_pid(hwnd)
    targets = [w["hwnd"] for w in list_windows() if w["titre"] and window_pid(w["hwnd"]) == pid]
    for h in targets or [hwnd]:
        close_window(h)
    return len(targets) or 1


user32.IsZoomed.argtypes = (wintypes.HWND,)


def is_maximized(hwnd: int) -> bool:
    return bool(user32.IsZoomed(wintypes.HWND(hwnd)))


def show_window(hwnd: int, cmd: int) -> None:
    user32.ShowWindow(wintypes.HWND(hwnd), cmd)


def activate(hwnd: int, timeout: float = 1.0) -> bool:
    """Met la fenêtre au premier plan (la restaure si elle est réduite)."""
    if user32.IsIconic(wintypes.HWND(hwnd)):
        user32.ShowWindow(wintypes.HWND(hwnd), 9)  # SW_RESTORE
    if foreground_window() == hwnd:
        return True
    # Windows n'autorise le changement de premier plan qu'après une saisie :
    # un appui/relâchement d'Alt (sans effet visible) lève cette restriction.
    send([_vk_event(0x12, False), _vk_event(0x12, True)])
    user32.SetForegroundWindow(wintypes.HWND(hwnd))
    end = time.time() + timeout
    while time.time() < end:
        if foreground_window() == hwnd:
            time.sleep(0.08)  # laisse la fenêtre se redessiner
            return True
        time.sleep(0.02)
    return False


def window_origin(hwnd: int) -> tuple[int, int]:
    """Coin supérieur gauche de la fenêtre (cadre compris) : repère des macros Dragon."""
    r = wintypes.RECT()
    user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    return r.left, r.top


def client_origin(hwnd: int) -> tuple[int, int]:
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(pt))
    return pt.x, pt.y


def single_instance(name: str = "Global\\VoceaDictee") -> bool:
    kernel32.CreateMutexW(None, False, name)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
