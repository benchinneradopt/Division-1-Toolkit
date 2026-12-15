@echo off
rem Builds "Division Toolkit.exe": one program that runs all four tools (no Python needed to run it).
rem Needs Python 3.8+ once, to build. Result: the "dist" folder.
cd /d "%~dp0"
set PY=python
where py >nul 2>nul && set PY=py -3

echo Installing / updating PyInstaller...
%PY% -m pip install --upgrade pyinstaller
if errorlevel 1 goto fail

echo.
echo Building Division Toolkit.exe ...
%PY% -m PyInstaller --noconfirm --clean --onefile --console --name "Division Toolkit" ^
  --add-data "ui;ui" --add-data "GUIDE.md;." ^
  --hidden-import division_toolkit --hidden-import texture_viewer --hidden-import audio_browser --hidden-import map_reader ^
  launcher.py
if errorlevel 1 goto fail

copy /y README.md dist\ >nul
copy /y GUIDE.md dist\ >nul
copy /y LICENSE dist\ >nul
echo.
echo Done: dist\Division Toolkit.exe
pause
exit /b 0

:fail
echo.
echo Build failed - see the messages above.
pause
exit /b 1
