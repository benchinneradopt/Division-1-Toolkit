@echo off
rem Builds "Division Toolkit.exe" - the Division Toolkit app (its own window, animated theme,
rem every tool inside it) from the source files in this folder. Needs Python 3.10+ (python.org) once, to build.
rem Result: dist\Division Toolkit\Division Toolkit.exe  and  dist\DivisionToolkit-windows.zip
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3

echo Checking Python...
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" || (echo Python 3.10 or newer is needed. Install it from python.org. & goto fail)

echo Installing / updating PyInstaller and PySide6 (Qt, about 300 MB the first time)...
%PY% -m pip install --upgrade pyinstaller PySide6-Essentials PySide6-Addons PySide6-WebEngine
if errorlevel 1 goto fail

echo.
echo Building Division Toolkit.exe ...
%PY% -m PyInstaller --noconfirm --clean --windowed --onedir --name "Division Toolkit" ^
  --icon "ui\icon.ico" --add-data "ui;ui" --add-data "GUIDE.md;." --add-data "PLUGINS.md;." --add-data "plugins;plugins" ^
  --hidden-import division_toolkit --hidden-import texture_viewer --hidden-import audio_browser --hidden-import map_reader --hidden-import setup_guide --collect-submodules dtcore --hidden-import csv --hidden-import pickle --hidden-import hashlib --hidden-import statistics --hidden-import sqlite3 ^
  --exclude-module tkinter --exclude-module PySide6.QtPdf --exclude-module PySide6.Qt3DCore --exclude-module PySide6.QtQuick3D --exclude-module PySide6.QtCharts --exclude-module PySide6.QtDataVisualization --exclude-module PySide6.QtMultimedia ^
  division_app.py
if errorlevel 1 goto fail

echo Removing Qt parts the app doesn't use...
%PY% prune_qt.py "dist\Division Toolkit"

copy /y README.md "dist\Division Toolkit\" >nul
copy /y GUIDE.md "dist\Division Toolkit\" >nul
copy /y PLUGINS.md "dist\Division Toolkit\" >nul
copy /y LICENSE "dist\Division Toolkit\" >nul
copy /y CHANGELOG.md "dist\Division Toolkit\" >nul

echo Cleaning up the temporary build folder...
rmdir /s /q build 2>nul
del /q "Division Toolkit.spec" 2>nul

echo Zipping...
powershell -NoProfile -Command "Compress-Archive -Force -Path 'dist\Division Toolkit' -DestinationPath 'dist\DivisionToolkit-windows.zip'"

echo.
echo Done.
echo   Program: dist\Division Toolkit\Division Toolkit.exe  (keep the _internal folder next to it)
echo   Zip to share: dist\DivisionToolkit-windows.zip
echo.
echo Opening the folder with the finished program...
explorer "dist\Division Toolkit"
pause
exit /b 0

:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
