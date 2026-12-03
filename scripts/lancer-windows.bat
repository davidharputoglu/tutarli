@echo off
rem Tutarli - lancement sous Windows (depuis le code source)
rem Double-cliquez sur ce fichier. Options : --port 8470  --host 0.0.0.0 (acces depuis le reseau)  --edition prive
setlocal
chcp 65001 >nul
title Tutarli
set "APPDIR=%~dp0.."
set "BASE=%LOCALAPPDATA%\Tutarli"
if not exist "%BASE%" if exist "%LOCALAPPDATA%\VerificateurDevisFacture" set "BASE=%LOCALAPPDATA%\VerificateurDevisFacture"
set "VENV=%BASE%\venv"
set "REQ=%APPDIR%\backend\requirements.txt"

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY goto nopython

if not exist "%VENV%\Scripts\python.exe" (
  echo Premiere utilisation : preparation de l'environnement Python, patientez...
  %PY% -m venv "%VENV%" || goto fail
  "%VENV%\Scripts\python.exe" -m pip install --upgrade pip >nul
)
fc /b "%REQ%" "%VENV%\requirements.installe.txt" >nul 2>nul
if errorlevel 1 (
  echo Installation des composants...
  "%VENV%\Scripts\python.exe" -m pip install -r "%REQ%" || goto fail
  copy /y "%REQ%" "%VENV%\requirements.installe.txt" >nul
)

where tesseract >nul 2>nul || if not exist "%ProgramFiles%\Tesseract-OCR\tesseract.exe" (
  echo.
  echo Le moteur OCR n'est pas installe : les scans et photos ne seront pas lus.
  echo Pour l'installer : clic droit sur scripts\installer-ocr-windows.ps1 puis "Executer avec PowerShell",
  echo ou bouton "Installer le moteur OCR" dans Parametres de l'application.
  echo.
)

set "PYTHONPATH=%APPDIR%\backend"
"%VENV%\Scripts\python.exe" -m vdf %*
goto :eof

:nopython
echo Python 3 n'est pas installe.
echo Installez-le avec :  winget install -e --id Python.Python.3.12
echo ou depuis https://www.python.org/downloads/ (cochez "Add python.exe to PATH"), puis relancez ce fichier.
pause
exit /b 1

:fail
echo L'installation a echoue. Verifiez la connexion internet puis relancez.
pause
exit /b 1
