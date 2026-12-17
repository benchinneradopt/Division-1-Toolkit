@echo off
cd /d "%~dp0"
rem Starts the Division Toolkit app from the source files (needs Python 3.10+ and: pip install PySide6).
rem Without PySide6 it starts the classic launcher window instead. If you have "Division Toolkit.exe", use that.
where pyw >nul 2>nul && (pyw -3 -c "import PySide6.QtWebEngineWidgets" 2>nul && (start "" pyw -3 division_app.py %* & exit /b 0))
where pythonw >nul 2>nul && (python -c "import PySide6.QtWebEngineWidgets" 2>nul && (start "" pythonw division_app.py %* & exit /b 0))
where pyw >nul 2>nul && (start "" pyw -3 launcher_gui.py %* & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw launcher_gui.py %* & exit /b 0)
python launcher.py %*
if errorlevel 1 pause
