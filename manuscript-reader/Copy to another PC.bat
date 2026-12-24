@echo off
title Copy Moon Manuscripts to another PC
cd /d "%~dp0"
set "PY=python\python.exe"
if not exist "%PY%" set "PY=venv\Scripts\python.exe"
echo Plug in a USB disk with at least 75 GB free.
echo.
set /p D=Letter of that disk (for example E): 
set "D=%D:~0,1%"
if not exist "%D%:\" (
  echo There is no disk %D%:
  pause
  exit /b 1
)
"%PY%" -X utf8 -W ignore tools\pack.py "%D%:\Moon Manuscripts"
echo.
pause
