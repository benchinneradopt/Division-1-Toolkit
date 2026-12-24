"""
Division Audio Browser - list, play and export the game's sounds and voice lines.

Separate app (own window, port 8789). Playback and .wav export use vgmstream-cli,
a free tool you download separately (the game's audio is Wwise Vorbis, which browsers
can't play). Without it you can still browse and export the original .wem files.

Run:  python audio_browser.py      (or "Start Audio Browser.bat")
"""
import hashlib
import os
import re
import threading

from dtcore import settings
from dtcore.archive import Archive, bad_name
from dtcore.audio import AudioIndex, wem_info, find_vgmstream, to_wav, download_vgmstream, VGM_URL, VGM_PAGE
from dtcore.server import App, FileResponse
from dtcore import wwise, mods

VERSION = "1.5.0"
APP = App("audio", VERSION, "audio.html")
STATE = {"index": None, "game": None}
LOCK = threading.Lock()


def index():
    game = APP.refresh_settings().get("game")
    if not game:
        raise RuntimeError("Choose the game folder first.")
    with LOCK:
        if STATE["index"] is None or STATE["game"] != game:
            STATE["index"] = AudioIndex(Archive.shared(game))
            STATE["game"] = game
        return STATE["index"]


def out_dir():
    return APP.settings.get("out") or os.path.join(settings.app_dir(), "output")


def tools_dir():
    return os.path.join(settings.config_dir(), "tools", "vgmstream")


def vgm():
    return find_vgmstream(APP.settings.get("vgmstream"), settings.app_dir(), tools_dir())


@APP.post("/api/audio/get_vgmstream")
def get_vgmstream(b):
    """Download vgmstream from its official GitHub release (only when the user clicks)."""
    def job(progress):
        exe = download_vgmstream(tools_dir(), progress)
        APP.save_settings(vgmstream=exe)
        return {"vgmstream": exe}
    return APP.run_job(job)


def cache_dir():
    d = os.path.join(settings.config_dir(), "audio_cache")
    os.makedirs(d, exist_ok=True)
    return d


def clean_cache(keep=300):
    d = cache_dir()
    files = sorted((os.path.getmtime(os.path.join(d, f)), f) for f in os.listdir(d) if f.endswith(".wav"))
    for _, f in files[:-keep]:
        try:
            os.remove(os.path.join(d, f))
        except OSError:
            pass


def check_src(ix, src):
    base = src.split("#", 1)[0]
    if base not in ix.a.entries or not (base.endswith(".wem") or base.endswith(".bnk")):
        raise KeyError("sound not found: %s" % src)
    if "#" in src and not src.split("#", 1)[1].isdigit():
        raise KeyError("bad sound id")
    return src


def label_of(ix, src):
    """A readable file name for exports."""
    if "#" in src:
        bank, wid = src.split("#", 1)
        name = ix.names.get(int(wid), {}).get("name") or wid
        return bank[len("rogue/sound/windows/"):-4] + "/" + re.sub(r'[<>:"\\|?*]', "_", name) + "_" + wid
    return src[:-4]


@APP.get("/api/status")
def status(q):
    try:
        ix = index()
    except Exception as ex:
        return {"version": VERSION, "loaded": False, "error": str(ex)}
    return {"version": VERSION, "loaded": True, "game": STATE["game"], "out": out_dir(), "vgmstream": vgm(),
            "vgm_url": VGM_URL, "vgm_page": VGM_PAGE, "vgm_dir": tools_dir(),
            "wwise": wwise_exe(), "wwise_page": wwise.WWISE_PAGE, "ffmpeg": bool(wwise.ffmpeg()),
            "languages": ix.languages, "banks": len(ix.banks), "loose": len(ix.loose), "named": len(ix.names)}


@APP.get("/api/audio/list")
def audio_list(q):
    ix = index()
    src = q.get("source", "sound")
    qq = q.get("q", "")
    try:
        rx = re.compile(qq, re.I) if qq else None
    except re.error:
        rx = re.compile(re.escape(qq), re.I)
    if src == "banks":
        items = [{"src": b, "name": b[len("rogue/sound/windows/"):], "bank": True} for b in ix.banks]
    elif src == "sound":
        items = [{"src": x["src"], "name": x["name"], "path": x["path"], "group": x["group"]} for x in ix.loose]
    elif src.startswith("voice:"):
        items = ix.voice(src[6:])
    elif src.startswith("bank:"):
        bank = src[5:]
        if bank not in ix.banks:
            raise KeyError("bank not found")
        info = ix.bank_list(bank)
        items = [{"src": "%s#%d" % (bank, w["id"]), "name": w["name"], "path": w["path"], "bytes": w["size"]}
                 for w in info["wems"]]
    else:
        raise ValueError("unknown source")
    if rx:
        items = [i for i in items if rx.search(i["name"]) or rx.search(i.get("path", ""))]
    off, lim = int(q.get("offset", 0)), min(1000, int(q.get("limit", 300)))
    return {"total": len(items), "items": items[off:off + lim]}


@APP.post("/api/audio/names")
def audio_names(b):
    """Resolve a list of sources received from another app."""
    ix = index()
    out = []
    for s in (b.get("names") or [])[:5000]:
        try:
            check_src(ix, s)
            out.append({"src": s, "name": s.rsplit("/", 1)[-1]})
        except KeyError:
            pass
    return {"total": len(out), "items": out}


@APP.get("/api/audio/info")
def audio_info(q):
    ix = index()
    src = check_src(ix, q["src"])
    if src.endswith(".bnk"):
        from dtcore.audio import bank_info
        i = bank_info(ix.a.read(src))
        return {"src": src, "bank": True, "version": i["version"], "bank_id": i["bank_id"], "sections": i["sections"],
                "sounds": len(i["wems"])}
    data = ix.get(src)
    info = wem_info(data)
    info["src"] = src
    wid = None if src.startswith("rogue/voice/") else re.search(r"(\d+)(?:\.wem)?$", src)
    meta = ix.names.get(int(wid.group(1))) if wid else None
    if meta:
        info.update({"wwise_name": meta["name"], "wwise_path": meta["path"], "in_bank": meta["bank"]})
    return info


@APP.get("/api/audio/play")
def audio_play(q):
    ix = index()
    src = check_src(ix, q["src"])
    key = hashlib.sha1(("%s|%s" % (STATE["game"], src)).encode()).hexdigest()[:20]
    wav = os.path.join(cache_dir(), key + ".wav")
    if not os.path.exists(wav):
        to_wav(vgm(), ix.get(src), wav)
        clean_cache()
    return FileResponse(wav, "audio/wav")


@APP.post("/api/audio/export")
def audio_export(b):
    ix = index()
    srcs = [check_src(ix, s) for s in (b.get("srcs") or [])]
    as_wav = bool(b.get("wav"))
    if not srcs:
        raise ValueError("nothing selected")
    tool = vgm() if as_wav else None
    if as_wav and not tool:
        raise RuntimeError("Set vgmstream-cli first (Settings) to export .wav.")
    dest = os.path.join(out_dir(), "audio")

    def job(progress):
        done, failed = 0, []
        for i, s in enumerate(srcs):
            if i % 10 == 0:
                progress("exporting %d / %d" % (i, len(srcs)))
            try:
                rel = label_of(ix, s)
                if bad_name(rel):
                    raise ValueError("name not allowed on Windows")
                p = os.path.join(dest, *rel.split("/")) + (".wav" if as_wav else (".bnk" if s.endswith(".bnk") else ".wem"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                if as_wav:
                    if s.endswith(".bnk"):
                        raise ValueError("export the sounds inside the bank, not the bank itself")
                    to_wav(tool, ix.get(s), p)
                else:
                    with open(p, "wb") as f:
                        f.write(ix.get(s))
                done += 1
            except Exception as ex:
                failed.append("%s (%s)" % (s, ex))
        return {"exported": done, "failed": failed[:50], "failed_count": len(failed), "out": dest}
    return APP.run_job(job)


def wwise_exe():
    return wwise.find_wwise(APP.settings.get("wwise"))


@APP.post("/api/audio/set_wwise")
def set_wwise(b):
    """Save where WwiseConsole is (a file or the Wwise folder). Empty: look again in the usual places."""
    p = (b.get("path") or "").strip().strip('"')
    if p:
        APP.save_settings(wwise=wwise.check_console(p))
    found = wwise_exe()
    return {"wwise": found}


@APP.post("/api/audio/open_wwise_page")
def open_wwise_page(b):
    """Open Audiokinetic's download page in the web browser (fixed address)."""
    import webbrowser
    webbrowser.open(wwise.WWISE_PAGE)
    return {"opened": wwise.WWISE_PAGE}


@APP.get("/api/audio/packs")
def audio_packs(q):
    return {"packs": [{"id": p["id"], "name": p["name"], "enabled": p["enabled"],
                       "sounds": sum(1 for t in p["textures"] if t.get("kind") == "audio")} for p in mods.list_packs()]}


@APP.post("/api/audio/replace")
def audio_replace(b):
    """Replace audio: your sound file (raw body) -> Wwise Vorbis .wem the size of the original -> a pack.
    query: src (the game sound), name (your file's name), pack (pack id, or empty for a new pack)."""
    q, data = b["query"], b["data"]
    ix = index()
    src = check_src(ix, q.get("src", ""))
    if src.endswith(".bnk") and "#" not in src:
        raise ValueError("Pick a sound inside the bank, not the bank itself.")
    name = os.path.basename(q.get("name") or "sound.wav")
    ext = os.path.splitext(name)[1].lower()
    if ext not in wwise.AUDIO_IN + (".wem",):
        raise ValueError("Use a sound file: %s." % ", ".join(wwise.AUDIO_IN + (".wem",)))
    if not data:
        raise ValueError("empty file")
    console = wwise_exe()
    if ext != ".wem" and not console:
        raise RuntimeError("WWISE_MISSING")
    orig = ix.get(src)
    info = wem_info(orig)
    pid = q.get("pack") or ""
    work = os.path.join(settings.config_dir(), "wwise_work")

    def job(progress):
        os.makedirs(work, exist_ok=True)
        if ext == ".wem":
            wem, rep = data, {"quality": None, "trimmed_to": None}
            if wwise.wem_codec(wem) != 0xFFFF:
                raise ValueError("This .wem isn't Wwise Vorbis. Give the original sound file instead.")
            wem = wem + b"\0" * max(0, len(orig) - len(wem))
        else:
            src_file = os.path.join(work, "upload" + ext)
            with open(src_file, "wb") as f:
                f.write(data)
            wem, rep = wwise.fit(console, src_file, len(orig), work, info.get("rate"), info.get("channels"), progress)
        progress("adding to the pack")
        target = pid
        if not target:
            target = mods.new_pack("Sound replacements", "", "Sounds replaced with the Audio Browser.")
        # a .wem given as is most likely came out of the game: it stays on this PC (never exported)
        r = mods.add_audio(ix.a, target, src, wem, ext == ".wem", "", name)
        if not r.get("ok"):
            raise ValueError("; ".join(r.get("problems") or ["could not add the sound"]))
        rep.update({"pack": target, "src": src, "original_seconds": info.get("seconds"), "room": len(orig),
                    "bytes": r.get("bytes")})
        return rep
    return APP.run_job(job)


def preload():
    try:
        if APP.settings.get("game"):
            print("Indexing audio ...")
            ix = index()
            print("%d banks, %d streamed sounds, %d languages." % (len(ix.banks), len(ix.loose), len(ix.languages)))
        if not vgm():
            print("Audio Browser: to play sounds, press Play once and choose Download vgmstream.")
    except Exception as ex:
        print("Could not load game folder: %s" % ex)


APP.on_ready = preload


def main():
    APP.serve()


if __name__ == "__main__":
    main()
