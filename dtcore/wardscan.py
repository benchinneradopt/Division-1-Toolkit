"""Wardrobe auto-scan: read item names from your own screenshots of the game's inventory or appearance screens and
match them to the Wardrobe's outfit items, so you can tick what you own in one go.

* Runs only on screenshots you pick, after the game has made them. The toolkit never looks at the game while it runs.
* Text is read on your PC: Windows' built-in text recognition (Windows 10 and 11, through PowerShell), or Tesseract if it
  is installed (Linux). Nothing is uploaded. The screenshot is written to a temporary file for the reader and deleted.
* Matches are only suggestions: the Wardrobe shows them for you to confirm before anything is ticked.
* Works with the game in English (the item names in the toolkit come from the English text).
"""
import base64
import difflib
import os
import re
import shutil
import subprocess
import tempfile

OCR_PS = r"""param([string]$Path)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
Add-Type -AssemblyName System.Drawing
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, [Type]$t) { $task = $asTask.MakeGenericMethod($t).Invoke($null, @($op)); $task.Wait(-1) | Out-Null; $task.Result }
# small game text reads better larger: up to 2x, within what the reader takes
$max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$src = [System.Drawing.Image]::FromFile($Path)
$k = [Math]::Min(2.0, $max / [Math]::Max($src.Width, $src.Height))
$big = New-Object System.Drawing.Bitmap ([int]($src.Width * $k)), ([int]($src.Height * $k))
$g = [System.Drawing.Graphics]::FromImage($big); $g.InterpolationMode = 'HighQualityBicubic'
$g.DrawImage($src, 0, 0, $big.Width, $big.Height); $g.Dispose(); $src.Dispose()
$tmp = [System.IO.Path]::ChangeExtension($Path, '.x2.png')
$big.Save($tmp, [System.Drawing.Imaging.ImageFormat]::Png); $big.Dispose()
try {
  $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($tmp)) ([Windows.Storage.StorageFile])
  $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
  $dec = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bmp = Await ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $eng = $null
  try { $null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]; $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US')) } catch {}
  if ($eng -eq $null) { $eng = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
  if ($eng -eq $null) { [Console]::Error.WriteLine('NO_OCR_LANGUAGE'); exit 3 }
  $res = Await ($eng.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
  $stream.Dispose()
  [Console]::OutputEncoding = [Text.Encoding]::UTF8
  $res.Lines | ForEach-Object { $_.Text }
} finally { Remove-Item -LiteralPath $tmp -ErrorAction SilentlyContinue }
"""

# single words that are also slot or menu labels on those screens: matched, but left unticked
GENERIC = {"backpack", "gloves", "holster", "jacket", "kneepads", "shirt", "vest", "pants", "shoes", "hat", "mask",
           "scarf", "jeans", "chinos", "beanie", "parka", "classic"}
NO_ENGINE = ("Reading text from screenshots needs Windows 10 or 11 (built in), or Tesseract on Linux "
             "(sudo apt install tesseract-ocr).")


class ScanError(Exception):
    pass


def _powershell():
    if os.name != "nt":
        return None
    root = os.environ.get("SystemRoot", r"C:\Windows")
    p = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return p if os.path.isfile(p) else shutil.which("powershell.exe")


def engine():
    if _powershell():
        return "windows"
    if shutil.which("tesseract"):
        return "tesseract"
    return None


def read_lines(path):
    """Text lines in an image file, with whichever reader this PC has."""
    eng = engine()
    if eng == "windows":
        ps1 = os.path.join(os.path.dirname(path), "dt_ocr.ps1")
        with open(ps1, "w", encoding="utf-8-sig") as f:
            f.write(OCR_PS)
        r = subprocess.run([_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", ps1, path],
                           capture_output=True, timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            err = r.stderr.decode("utf-8", "replace")
            if "NO_OCR_LANGUAGE" in err:
                raise ScanError("Windows has no text recognition for your language. Add English in Settings > Time & "
                                "language > Language, then try again.")
            raise ScanError("Windows couldn't read the screenshot: " + (err.strip().splitlines() or ["unknown error"])[-1][:200])
        return [l.strip() for l in r.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
    if eng == "tesseract":
        r = subprocess.run(["tesseract", path, "-"], capture_output=True, timeout=120)
        return [l.strip() for l in r.stdout.decode("utf-8", "replace").splitlines() if l.strip()]
    raise ScanError(NO_ENGINE)


def _words(s):
    return [w for w in re.sub(r"[^a-z0-9]+", " ", s.lower()).split() if w]


def match(lines, items):
    """{item name: [ids]} for names read in the lines. The game sometimes orders the words differently from its item
    data ("Hiking jacket - Green" for "Green hiking jacket"), so names match on their words in any order."""
    by_key = {}
    for it in items:
        ws = _words(it.get("name", ""))
        if ws:
            by_key.setdefault(" ".join(sorted(ws)), {"name": it["name"], "ids": [], "slot": it.get("slot_label", "")})["ids"].append(it["id"])
    keys = list(by_key)
    found = {}
    for line in lines:
        ws = _words(line)
        if not ws or len(" ".join(ws)) < 3:
            continue
        cands = set()
        # bits the reader makes of icons and numbers next to a name ("Rn 7", "oz") are left out of the whole-line match
        clean = [w for w in ws if len(w) > 2 and not any(c.isdigit() for c in w)] or ws
        k = " ".join(sorted(clean))
        if k in by_key:
            cands.add((k, 1.0))
        else:
            # a line can hold a name and more: runs of 2 to 6 words are suggestions only (the rest of the line may be
            # a colour this name doesn't have, as in "Hiking jacket - Ruby")
            for n in range(min(6, len(ws)), 1, -1):
                for i in range(len(ws) - n + 1):
                    kk = " ".join(sorted(ws[i:i + n]))
                    if kk in by_key:
                        cands.add((kk, 0.8))
            if not cands and len(k) >= 8:
                for kk in difflib.get_close_matches(k, keys, n=1, cutoff=0.9):
                    cands.add((kk, round(difflib.SequenceMatcher(None, k, kk).ratio(), 2)))
        for kk, score in cands:
            e = by_key[kk]
            f = found.setdefault(e["name"], {"name": e["name"], "ids": e["ids"], "slot": e["slot"], "line": line, "score": score})
            if score > f["score"]:
                f.update(line=line, score=score)
    out = []
    for f in found.values():
        f["sure"] = f["score"] >= 0.95 and f["name"].lower() not in GENERIC
        out.append(f)
    out.sort(key=lambda f: (not f["sure"], f["slot"], f["name"].lower()))
    return out


def scan(image_b64, items):
    """One screenshot (base64 PNG, JPG or BMP) -> {"lines": n, "found": [...], "engine": ...}"""
    data = base64.b64decode(image_b64)
    if len(data) > 40 * 1024 * 1024:
        raise ScanError("That screenshot is too large.")
    ext = ".png" if data[:4] == b"\x89PNG" else ".jpg" if data[:2] == b"\xff\xd8" else ".bmp" if data[:2] == b"BM" else None
    if not ext:
        raise ScanError("Pick PNG, JPG or BMP screenshots.")
    d = tempfile.mkdtemp(prefix="dt_scan_")
    try:
        p = os.path.join(d, "shot" + ext)
        with open(p, "wb") as f:
            f.write(data)
        lines = read_lines(p)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return {"lines": len(lines), "found": match(lines, items), "engine": engine()}
