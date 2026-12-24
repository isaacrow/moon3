@echo off
cd /d "%~dp0"
venv\Scripts\python.exe -X utf8 tools\connect_telegram.py
pause
