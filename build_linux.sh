#!/bin/sh
# Builds the Linux program: dist/division-toolkit/division-toolkit
# and a ready-to-share dist/DivisionToolkit-linux-x86_64.tar.gz
# Needs Python 3.10+ (Arch: sudo pacman -S python; Debian/Ubuntu: sudo apt install python3-venv). PySide6 is installed by the script.
set -e
cd "$(dirname "$0")"
python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || { echo "Python 3.10 or newer is needed."; exit 1; }
python3 -m venv .buildenv
. .buildenv/bin/activate
pip install --upgrade pip pyinstaller PySide6-Essentials PySide6-Addons PySide6-WebEngine
pyinstaller --noconfirm --clean --windowed --onedir --name division-toolkit \
  --add-data "ui:ui" --add-data "GUIDE.md:." --add-data "PLUGINS.md:." --add-data "plugins:plugins" \
  --hidden-import division_toolkit --hidden-import texture_viewer --hidden-import audio_browser --hidden-import map_reader --hidden-import setup_guide --collect-submodules dtcore --hidden-import csv --hidden-import pickle --hidden-import hashlib --hidden-import statistics --hidden-import sqlite3 \
  --exclude-module tkinter --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick3D --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization --exclude-module PySide6.QtMultimedia \
  division_app.py
python prune_qt.py dist/division-toolkit
deactivate
cp README.md GUIDE.md PLUGINS.md LICENSE CHANGELOG.md dist/division-toolkit/
rm -rf build division-toolkit.spec
chmod +x dist/division-toolkit/division-toolkit
tar -C dist -czf dist/DivisionToolkit-linux-x86_64.tar.gz division-toolkit
echo
echo "Done:"
echo "  Program:      dist/division-toolkit/division-toolkit"
echo "  Tar to share: dist/DivisionToolkit-linux-x86_64.tar.gz"
