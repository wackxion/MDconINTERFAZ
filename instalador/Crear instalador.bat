@echo off
title Crear instalador
cd /d "%~dp0.."
if not exist ".venv\listo.txt" (
  echo Primero abri Iniciar.bat una vez, para que se instale lo necesario.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q pyinstaller
".venv\Scripts\python.exe" instalador\crear.py
pause
