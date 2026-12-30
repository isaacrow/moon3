@echo off
rem Opens the PDF library's door for Moon (mooon.site). Start the library itself first; it stays a separate program.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 door.py) || (python door.py)
pause
