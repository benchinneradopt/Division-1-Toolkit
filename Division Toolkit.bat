@echo off
cd /d "%~dp0"
title Division Toolkit
where py >nul 2>nul && (py -3 launcher.py %*) || (python launcher.py %*)
if errorlevel 1 pause
