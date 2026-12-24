"""
Blender (optional): only needed to edit emotes. The toolkit never downloads or installs it: Blender is free and
open source (GPL), from blender.org or Steam, and the setup guide only opens the download page and finds it once
it is installed. Any other program that can edit a glTF .glb animation works too.
"""
import glob
import os
import re
import shutil

PAGE = "https://www.blender.org/download/"


def _steam_roots():
    roots = []
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.append(winreg.QueryValueEx(k, "SteamPath")[0])
        except OSError:
            pass
        for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
            if base:
                roots.append(os.path.join(base, "Steam"))
    else:
        roots += [os.path.expanduser(p) for p in ("~/.steam/steam", "~/.local/share/Steam",
                                                  "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")]
    libs = []
    for r in roots:
        if not os.path.isdir(r):
            continue
        libs.append(r)
        vdf = os.path.join(r, "steamapps", "libraryfolders.vdf")
        try:
            with open(vdf, encoding="utf-8", errors="replace") as f:
                libs += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
    return list(dict.fromkeys(libs))


def candidates():
    exe = "blender.exe" if os.name == "nt" else "blender"
    out = []
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                out += sorted(glob.glob(os.path.join(base, "Blender Foundation", "Blender*", exe)), reverse=True)
                out += sorted(glob.glob(os.path.join(base, "Programs", "Blender Foundation", "Blender*", exe)), reverse=True)
    else:
        w = shutil.which("blender")
        if w:
            out.append(w)
        out += ["/usr/bin/blender", "/snap/bin/blender", "/var/lib/flatpak/exports/bin/org.blender.Blender",
                os.path.expanduser("~/.local/share/flatpak/exports/bin/org.blender.Blender"),
                "/Applications/Blender.app/Contents/MacOS/Blender"]
    for lib in _steam_roots():
        out.append(os.path.join(lib, "steamapps", "common", "Blender", exe))
    return out


def find(configured=None):
    """Blender's program, or None."""
    if configured and os.path.isfile(configured):
        return configured
    if configured and os.path.isdir(configured):
        for n in ("blender.exe", "blender"):
            if os.path.isfile(os.path.join(configured, n)):
                return os.path.join(configured, n)
    for p in candidates():
        if os.path.isfile(p):
            return p
    return None


def check(path):
    p = find(path)
    if not p or not re.match(r"(?i)^(blender(\.exe)?|org\.blender\.blender)$", os.path.basename(p)):
        raise ValueError("That isn't Blender. Pick blender.exe in Blender's folder (for example "
                         "C:\\Program Files\\Blender Foundation\\Blender 4.2), or the folder itself.")
    return p
