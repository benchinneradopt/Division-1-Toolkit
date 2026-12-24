"""
Replace audio: turn your own sound file into the game's audio format (Wwise Vorbis .wem) that fits the sound
it replaces.

Wwise Vorbis can only be written by Audiokinetic's own tool, so this needs Wwise installed (free: the Audiokinetic
Launcher with a free account, https://www.audiokinetic.com/en/download/). The toolkit runs its command-line
converter, WwiseConsole, in a small project of its own under the toolkit's settings folder.

  your file (.wav; .mp3/.ogg/.flac/.m4a too when ffmpeg is installed)
    -> 16-bit PCM .wav (ffmpeg, or read as is)
    -> WwiseConsole convert-external-source, Vorbis quality High, then Medium, then Low
    -> still too big: the end is trimmed (with a short fade) until it fits
    -> padded with zeros to the original's size (the game's files must keep their size)
"""
import array
import glob
import os
import shutil
import struct
import subprocess
import sys
import wave

WWISE_PAGE = "https://www.audiokinetic.com/en/download/"
QUALITIES = ("Vorbis Quality High", "Vorbis Quality Medium", "Vorbis Quality Low")
AUDIO_IN = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".wma", ".opus")


class WwiseError(RuntimeError):
    pass


def _console_in(root):
    if not root:
        return None
    for rel in (("Authoring", "x64", "Release", "bin", "WwiseConsole.exe"), ("Authoring", "Win32", "Release", "bin", "WwiseConsole.exe"),
                ("WwiseConsole.sh",), ("Authoring", "macosx_xcode4", "Release", "bin", "WwiseConsole.sh")):
        p = os.path.join(root, *rel)
        if os.path.isfile(p):
            return p
    return None


def find_wwise(configured=None):
    """Path of WwiseConsole, or None. Looks at the saved path, WWISEROOT (set by the Wwise installer) and the
    usual install folders; the newest version wins."""
    if configured and os.path.isfile(configured):
        return configured
    if configured and os.path.isdir(configured) and _console_in(configured):
        return _console_in(configured)
    p = _console_in(os.environ.get("WWISEROOT"))
    if p:
        return p
    roots = []
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), r"C:\Program Files (x86)",
                 r"C:\Program Files", "/Applications"):
        if base:
            roots += glob.glob(os.path.join(base, "Audiokinetic", "Wwise*"))
    for r in sorted(set(roots), reverse=True):
        p = _console_in(r)
        if p:
            return p
    return None


def check_console(path):
    """Is this a WwiseConsole we can run? Returns the path or raises."""
    p = find_wwise(path)
    if not p or not os.path.basename(p).lower().startswith("wwiseconsole"):
        raise WwiseError("That isn't WwiseConsole. Pick WwiseConsole.exe in the Wwise folder "
                         "(Authoring\\x64\\Release\\bin), or the Wwise folder itself.")
    return p


def _run(cmd, cwd=None, timeout=600):
    flags = 0x08000000 if os.name == "nt" else 0       # CREATE_NO_WINDOW
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, creationflags=flags)
    if r.returncode not in (0, 2):                     # 2: finished with warnings
        tail = (r.stdout + r.stderr).strip().splitlines()[-6:]
        raise WwiseError("Wwise could not convert the sound:\n" + "\n".join(tail))
    return r


def project(console, work):
    """A small Wwise project of the toolkit's own (made once)."""
    proj = os.path.join(work, "ToolkitConvert", "ToolkitConvert.wproj")
    if not os.path.isfile(proj):
        os.makedirs(work, exist_ok=True)
        _run([console, "create-new-project", proj, "--platform", "Windows", "--quiet"], cwd=work)
        if not os.path.isfile(proj):
            raise WwiseError("Wwise could not make its conversion project in %s." % work)
    return proj


def ffmpeg():
    return shutil.which("ffmpeg")


def to_pcm_wav(src, dst, rate=None, channels=None):
    """Any supported file -> 16-bit PCM .wav (rate and channels like the sound it replaces, when ffmpeg is there)."""
    ext = os.path.splitext(src)[1].lower()
    ff = ffmpeg()
    if ff:
        cmd = [ff, "-y", "-v", "error", "-i", src, "-acodec", "pcm_s16le"]
        if rate:
            cmd += ["-ar", str(rate)]
        if channels:
            cmd += ["-ac", str(channels)]
        _run(cmd + [dst])
        return dst
    if ext != ".wav":
        raise WwiseError("This sound is %s. Without ffmpeg installed, use a .wav file (or install ffmpeg)." % ext)
    with wave.open(src, "rb") as w:
        if w.getsampwidth() != 2:
            raise WwiseError("Use a 16-bit .wav file (this one is %d-bit), or install ffmpeg." % (8 * w.getsampwidth()))
    shutil.copyfile(src, dst)
    return dst


def wav_seconds(path):
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def trim_wav(src, dst, seconds, fade=0.05):
    """Keep the first `seconds`, fading out over the last `fade` seconds."""
    with wave.open(src, "rb") as w:
        ch, rate, n = w.getnchannels(), w.getframerate(), w.getnframes()
        keep = max(1, min(n, int(seconds * rate)))
        frames = w.readframes(keep)
    a = array.array("h")
    a.frombytes(frames)
    if sys.byteorder == "big":
        a.byteswap()
    nf = min(keep, max(1, int(fade * rate)))
    for i in range(nf):
        g = 1.0 - (i + 1) / float(nf)
        f = keep - nf + i
        for c in range(ch):
            a[f * ch + c] = int(a[f * ch + c] * g)
    if sys.byteorder == "big":
        a.byteswap()
    with wave.open(dst, "wb") as o:
        o.setnchannels(ch)
        o.setsampwidth(2)
        o.setframerate(rate)
        o.writeframes(a.tobytes())
    return dst


def convert(console, wav, work, quality):
    """One .wav -> .wem with a Wwise conversion setting. Returns the .wem bytes."""
    proj = project(console, work)
    out = os.path.join(work, "out")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    lst = os.path.join(work, "sources.wsources")
    with open(lst, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<ExternalSourcesList SchemaVersion="1" Root="%s">\n'
                '  <Source Path="%s" Conversion="%s"/>\n</ExternalSourcesList>\n'
                % (os.path.dirname(wav), os.path.basename(wav), quality))
    _run([console, "convert-external-source", proj, "--platform", "Windows", "--source-file", lst, "--output", out, "--quiet"], cwd=work)
    found = [os.path.join(r, n) for r, _, fs in os.walk(out) for n in fs if n.lower().endswith(".wem")]
    if not found:
        raise WwiseError("Wwise finished but made no .wem (conversion setting %r)." % quality)
    with open(found[0], "rb") as f:
        return f.read()


def fit(console, src, size, work, rate=None, channels=None, progress=None):
    """Your sound as a .wem of at most `size` bytes. Returns (wem bytes padded to size, report)."""
    progress = progress or (lambda m: None)
    os.makedirs(work, exist_ok=True)
    wav = to_pcm_wav(src, os.path.join(work, "in.wav"), rate, channels)
    secs = wav_seconds(wav)
    rep = {"seconds": round(secs, 2), "quality": None, "trimmed_to": None, "bytes": None, "room": size}
    cur = wav
    for attempt in range(8):
        for q in QUALITIES:
            progress("converting (%s)" % q.replace("Vorbis Quality ", "quality ").lower())
            wem = convert(console, cur, work, q)
            if len(wem) <= size:
                rep.update(quality=q, bytes=len(wem))
                return wem + b"\0" * (size - len(wem)), rep
        # still too big at the lowest quality: keep less of the end
        now = wav_seconds(cur)
        keep = now * min(0.9, 0.97 * size / float(len(wem)))
        if keep < 0.05:
            break
        progress("too long for the original's space: trimming to %.2f s" % keep)
        cur = trim_wav(wav, os.path.join(work, "trim.wav"), keep)
        rep["trimmed_to"] = round(keep, 2)
    raise WwiseError("Your sound can't be made small enough for this slot (%d bytes). Pick a shorter sound or a "
                     "longer original." % size)


def wem_codec(data):
    """Format tag of a .wem (0xFFFF = Wwise Vorbis)."""
    if data[:4] not in (b"RIFF", b"RIFX") or data[8:12] != b"WAVE":
        raise ValueError("not a .wem (RIFF/WAVE) file")
    p = 12
    while p + 8 <= len(data):
        cid, n = data[p:p + 4], struct.unpack_from("<I", data, p + 4)[0]
        if cid == b"fmt ":
            return struct.unpack_from("<H", data, p + 8)[0]
        p += 8 + n + (n & 1)
    raise ValueError("no fmt chunk")
