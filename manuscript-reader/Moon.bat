@echo off
title Moon Manuscripts
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set PYTHONNOUSERSITE=1
if not defined READER_PORT set READER_PORT=8790
if exist pics set READER_OWN_FOLDER=1
set "PYW=python\pythonw.exe"
if not exist "%PYW%" set "PYW=venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
  echo Python is missing from this folder. Copy the whole folder again.
  pause
  exit /b 1
)
curl -s -o nul http://127.0.0.1:%READER_PORT%/ && goto open
start "" "%PYW%" tools\at_start.py
echo Opening Moon Manuscripts. The first time can take a few minutes...
set /a N=0
:wait
curl -s -o nul http://127.0.0.1:%READER_PORT%/ && goto open
set /a N+=1
if %N%==300 (
  echo It did not start. What went wrong is written in runs\app.log
  pause
  exit /b 1
)
timeout /t 2 >nul
goto wait
:open
start "" http://localhost:%READER_PORT%
