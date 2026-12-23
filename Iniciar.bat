@echo off
title Convertir a Markdown
cd /d "%~dp0"

rem listo.txt es una copia de requirements.txt: si cambia, se instala lo que falta.
fc /b requirements.txt ".venv\listo.txt" >nul 2>nul
if not errorlevel 1 goto abrir

echo Instalando lo necesario. Hace falta internet y puede tardar unos minutos.
echo.
if exist ".venv\Scripts\python.exe" goto bibliotecas
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if errorlevel 1 goto sinpython

:bibliotecas
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto sininstalar
copy /y requirements.txt ".venv\listo.txt" >nul

:abrir
start "" ".venv\Scripts\pythonw.exe" iniciar.py %*
exit /b

:sinpython
echo.
echo No se encontro Python. Instalalo desde https://www.python.org/downloads/ y volve a abrir Iniciar.bat.
pause
exit /b 1

:sininstalar
echo.
echo No se pudo instalar MarkItDown. Revisa la conexion a internet y volve a abrir Iniciar.bat.
pause
exit /b 1
