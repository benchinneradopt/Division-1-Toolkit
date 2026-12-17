"""
Shrinks a PyInstaller build of division_app.py: removes the Qt libraries, plugins, QML files and
translations the app never loads. Run after PyInstaller:  python prune_qt.py dist/<program folder>

Keeps every Qt library that the Qt modules the app imports depend on (followed through their
dependencies), the page engine's helper process and resources, and English plus a few common
languages for the page engine. Works on Linux (.so) and Windows (.dll) builds.
"""
import os
import re
import shutil
import subprocess
import sys

USED = ["QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtWebEngineCore", "QtWebEngineWidgets", "QtWebChannel",
        "QtOpenGL", "QtOpenGLWidgets", "QtPrintSupport", "QtPositioning", "QtQuick", "QtQml", "QtQmlModels",
        "QtQmlMeta", "QtQmlWorkerScript", "QtQuickWidgets", "QtDBus", "QtSvg", "QtXcbQpa", "QtWaylandClient",
        "QtEglFSDeviceIntegration", "QtWaylandEglClientHwIntegration"]
KEEP_PLUGIN_DIRS = {"platforms", "imageformats", "xcbglintegrations", "tls", "platformthemes", "platforminputcontexts",
                    "wayland-shell-integration", "wayland-graphics-integration-client", "wayland-decoration-client",
                    "iconengines", "styles", "egldeviceintegrations", "networkinformation"}
KEEP_LOCALES = {"en-US", "en-GB", "de", "fr", "es", "it", "pl", "pt-BR", "ru", "ja", "ko", "zh-CN", "nl", "tr"}


def size(path):
    t = 0
    for root, _, files in os.walk(path):
        for f in files:
            try:
                t += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return t


def needed_linux(lib_dir, start):
    """Qt libraries reachable from the start files through ELF NEEDED entries."""
    seen, todo = set(), list(start)
    while todo:
        f = todo.pop()
        try:
            out = subprocess.run(["readelf", "-d", f], capture_output=True, text=True).stdout
        except OSError:
            out = subprocess.run(["objdump", "-p", f], capture_output=True, text=True).stdout
        for m in re.finditer(r"(libQt6\w+\.so\.6)", out):
            name = m.group(1)
            if name not in seen:
                seen.add(name)
                p = os.path.join(lib_dir, name)
                if os.path.exists(p):
                    todo.append(p)
    return seen


def main(dist):
    internal = os.path.join(dist, "_internal") if os.path.isdir(os.path.join(dist, "_internal")) else dist
    ps = os.path.join(internal, "PySide6")
    qt = os.path.join(ps, "Qt") if os.path.isdir(os.path.join(ps, "Qt")) else ps
    before = size(dist)
    win = os.name == "nt" or any(f.endswith(".dll") for f in os.listdir(ps))
    removed = 0
    if not win:
        lib = os.path.join(qt, "lib")
        start = [os.path.join(ps, m + ".abi3.so") for m in USED if os.path.exists(os.path.join(ps, m + ".abi3.so"))]
        start += [os.path.join(lib, "libQt6%s.so.6" % m[2:]) for m in USED if os.path.exists(os.path.join(lib, "libQt6%s.so.6" % m[2:]))]
        start += [os.path.join(qt, "libexec", f) for f in os.listdir(os.path.join(qt, "libexec"))] if os.path.isdir(os.path.join(qt, "libexec")) else []
        for d in KEEP_PLUGIN_DIRS:
            pd = os.path.join(qt, "plugins", d)
            if os.path.isdir(pd):
                start += [os.path.join(pd, f) for f in os.listdir(pd)]
        keep = needed_linux(lib, start) | {"libQt6%s.so.6" % m[2:] for m in USED}
        for f in os.listdir(lib):
            if f.startswith("libQt6") and f not in keep:
                os.remove(os.path.join(lib, f))
                removed += 1
    else:
        # Windows: PyInstaller already picks DLLs by dependency; drop the obvious extras
        for f in os.listdir(ps):
            if re.match(r"Qt6(3D|Quick3D|Charts|DataVisualization|Graphs|Multimedia|Pdf|Location|Sensors|SerialPort|"
                        r"Test|Designer|Help|ShaderTools|SpatialAudio|TextToSpeech|VirtualKeyboard|Scxml|StateMachine|"
                        r"RemoteObjects|Bluetooth|Nfc|Sql|SvgWidgets|UiTools)", f) and f.endswith(".dll"):
                os.remove(os.path.join(ps, f))
                removed += 1
    pl = os.path.join(qt, "plugins")
    if os.path.isdir(pl):
        for d in os.listdir(pl):
            if d not in KEEP_PLUGIN_DIRS:
                shutil.rmtree(os.path.join(pl, d), ignore_errors=True)
    shutil.rmtree(os.path.join(qt, "qml"), ignore_errors=True)
    tr = os.path.join(qt, "translations")
    if os.path.isdir(tr):
        for f in os.listdir(tr):
            p = os.path.join(tr, f)
            if f == "qtwebengine_locales":
                for loc in os.listdir(p):
                    if loc[:-4] not in KEEP_LOCALES:
                        os.remove(os.path.join(p, loc))
            elif os.path.isfile(p):
                os.remove(p)
    after = size(dist)
    print("prune_qt: removed %d libraries; %.0f MB -> %.0f MB" % (removed, before / 2**20, after / 2**20))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "dist/division-toolkit")
