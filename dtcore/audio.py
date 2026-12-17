"""
Audio: Wwise .wem / .bnk inside the main archive.

  rogue/voice/windows/<language>/...  loose voice lines (.wem, named)
  rogue/sound/windows/[dlc_x/]<id>.wem streamed sounds, named only by Wwise ID
  rogue/sound/windows/*.bnk           sound banks: BKHD, DIDX (id, offset, size), DATA
  rogue/sound/windows/*.txt           Wwise "SoundbanksInfo" tables: ID -> name, source path

All game audio is Wwise Vorbis (format tag 0xFFFF). Browsers cannot play that, so
conversion to .wav uses vgmstream-cli (a separate free tool the user downloads).
"""
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

SOUND = "rogue/sound/windows/"
VOICE = "rogue/voice/windows/"
CODECS = {0x0001: "PCM", 0x0002: "ADPCM", 0x0069: "IMA ADPCM", 0xFFFF: "Wwise Vorbis", 0x3040: "Opus", 0x3041: "Opus (WEM)"}


def wem_info(data):
    """Basic facts from a RIFF .wem header (no decoding)."""
    if data[:4] not in (b"RIFF", b"RIFX") or data[8:12] != b"WAVE":
        raise ValueError("not a RIFF/WAVE file")
    p, fmt, data_size = 12, None, None
    while p + 8 <= len(data):
        cid = data[p:p + 4]
        n = struct.unpack_from("<I", data, p + 4)[0]
        if cid == b"fmt ":
            fmt = data[p + 8:p + 8 + n]
        elif cid == b"data":
            data_size = n
        p += 8 + n + (n & 1)
    if not fmt:
        raise ValueError("no fmt chunk")
    tag, ch, rate, avg = struct.unpack_from("<HHII", fmt, 0)
    info = {"codec": CODECS.get(tag, "0x%04X" % tag), "channels": ch, "rate": rate, "bytes": len(data)}
    seconds = None
    if tag == 0xFFFF and len(fmt) >= 0x1C:
        samples = struct.unpack_from("<I", fmt, 0x18)[0]
        if rate and 0 < samples < rate * 3600 * 4:
            seconds = samples / rate
    if seconds is None and avg and data_size:
        seconds = data_size / avg
    info["seconds"] = round(seconds, 2) if seconds else None
    return info


def bank_sections(data):
    out = {}
    p = 0
    while p + 8 <= len(data):
        sid = data[p:p + 4].decode("latin-1")
        n = struct.unpack_from("<I", data, p + 4)[0]
        out[sid] = (p + 8, n)
        p += 8 + n
    return out


def bank_info(data):
    secs = bank_sections(data)
    if "BKHD" not in secs:
        raise ValueError("not a Wwise bank")
    o, _ = secs["BKHD"]
    version, bank_id = struct.unpack_from("<II", data, o)
    wems = []
    if "DIDX" in secs and "DATA" in secs:
        do, dn = secs["DIDX"]
        base = secs["DATA"][0]
        for i in range(dn // 12):
            wid, off, size = struct.unpack_from("<III", data, do + 12 * i)
            wems.append({"id": wid, "offset": base + off, "size": size})
    return {"version": version, "bank_id": bank_id, "sections": sorted(secs), "wems": wems}


def bank_wem(data, wem_id):
    for w in bank_info(data)["wems"]:
        if w["id"] == wem_id:
            return data[w["offset"]:w["offset"] + w["size"]]
    raise KeyError("sound %d not in this bank" % wem_id)


def parse_names_txt(text, bank):
    """Wwise SoundbanksInfo .txt -> {id: {name, path, kind, bank}}"""
    out = {}
    section = None
    for line in text.splitlines():
        if not line.strip():
            continue
        if not line.startswith("\t"):
            section = line.split("\t")[0]
            continue
        cols = line.split("\t")
        if len(cols) < 3 or not cols[1].isdigit():
            continue
        if section in ("In Memory Audio", "Streamed Audio"):
            out[int(cols[1])] = {"name": cols[2], "kind": section, "bank": bank,
                                 "path": cols[5] if len(cols) > 5 else ""}
    return out


class AudioIndex:
    """Everything the Audio Browser lists, built from the archive's file names and the .txt tables."""

    def __init__(self, archive, progress=None):
        self.a = archive
        self.names = {}
        sound = archive.under(SOUND)
        for n in sound:
            if n.endswith(".txt"):
                bank = n[len(SOUND):-4] + ".bnk"
                try:
                    self.names.update(parse_names_txt(archive.read_text(n), bank))
                except Exception:
                    pass
        self.banks = [n for n in sound if n.endswith(".bnk")]
        self.loose = []
        for n in sound:
            if n.endswith(".wem"):
                m = re.search(r"(\d+)\.wem$", n)
                wid = int(m.group(1)) if m else None
                meta = self.names.get(wid, {})
                self.loose.append({"src": n, "id": wid, "name": meta.get("name") or n.rsplit("/", 1)[-1],
                                   "path": meta.get("path", ""), "group": n[len(SOUND):].split("/")[0] if "/" in n[len(SOUND):] else "sound"})
        self.languages = sorted({n[len(VOICE):].split("/")[0] for n in archive.under(VOICE)})
        self._bank_cache = {}

    def voice(self, language):
        pre = VOICE + language + "/"
        return [{"src": n, "name": n[len(pre):]} for n in self.a.under(pre) if n.endswith(".wem")]

    def bank_list(self, bank):
        if bank not in self._bank_cache:
            info = bank_info(self.a.read(bank))
            for w in info["wems"]:
                meta = self.names.get(w["id"], {})
                w["name"] = meta.get("name") or str(w["id"])
                w["path"] = meta.get("path", "")
            self._bank_cache[bank] = info
        return self._bank_cache[bank]

    def get(self, src):
        """src is an archive path, or 'bank.bnk#id' for a sound inside a bank."""
        if "#" in src:
            bank, wid = src.split("#", 1)
            return bank_wem(self.a.read(bank), int(wid))
        return self.a.read(src)


VGM_EXE = "vgmstream-cli.exe" if os.name == "nt" else "vgmstream-cli"
VGM_ASSET = "vgmstream-win64.zip" if os.name == "nt" else ("vgmstream-mac.zip" if sys.platform == "darwin" else "vgmstream-linux.zip")
VGM_URL = "https://github.com/vgmstream/vgmstream/releases/latest/download/" + VGM_ASSET
VGM_PAGE = "https://github.com/vgmstream/vgmstream/releases/latest"


def find_vgmstream(configured=None, here=None, tools_dir=None):
    cands = []
    if configured:
        cands.append(configured)
    exe = VGM_EXE
    if tools_dir:
        cands.append(os.path.join(tools_dir, exe))
    if here:
        for sub in ("", "tools", os.path.join("tools", "vgmstream"), "vgmstream"):
            cands.append(os.path.join(here, sub, exe))
    w = shutil.which("vgmstream-cli")
    if w:
        cands.append(w)
    for c in cands:
        if c and os.path.isfile(c):
            return c
    return None


def to_wav(vgm, wem_bytes, dest):
    """Convert .wem bytes to a .wav file with vgmstream-cli."""
    if not vgm:
        raise RuntimeError("vgmstream-cli not set. Download vgmstream and choose vgmstream-cli.exe in Settings.")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in.wem")
        with open(src, "wb") as f:
            f.write(wem_bytes)
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        r = subprocess.run([vgm, "-o", dest, src], capture_output=True, timeout=120, creationflags=flags)
        if r.returncode != 0 or not os.path.exists(dest):
            msg = (r.stderr or r.stdout or b"").decode("utf-8", "replace").strip().splitlines()
            raise RuntimeError("vgmstream could not convert this sound: %s" % (msg[-1] if msg else "unknown error"))
    return dest


def download_vgmstream(dest, progress=None, max_bytes=150 * 1024 * 1024):
    """Download the official vgmstream release from GitHub and unpack it into dest.
    Returns the path of vgmstream-cli. Only runs when the user clicks the button."""
    os.makedirs(dest, exist_ok=True)
    req = urllib.request.Request(VGM_URL, headers={"User-Agent": "DivisionToolkit"})
    tmp = os.path.join(dest, "download.zip.part")
    got = 0
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            got += len(chunk)
            if got > max_bytes:
                raise RuntimeError("download is unexpectedly large - stopped")
            f.write(chunk)
            if progress:
                progress("downloading %s: %.1f MB%s" % (VGM_ASSET, got / 1048576.0,
                         " of %.1f MB" % (total / 1048576.0) if total else ""))
    if progress:
        progress("unpacking")
    exe = None
    with zipfile.ZipFile(tmp) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            base = os.path.basename(info.filename.replace("\\", "/"))
            if not base or base.startswith(".") or "/.." in "/" + info.filename:
                continue
            out = os.path.join(dest, base)          # flatten: no folders, no path tricks
            with z.open(info) as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)
            if base.lower() == VGM_EXE.lower():
                exe = out
    os.remove(tmp)
    if not exe:
        raise RuntimeError("%s was not in the download" % VGM_EXE)
    if os.name != "nt":
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return exe
