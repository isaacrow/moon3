@echo off
title Moon Manuscripts
set "FROM=%~dp0Moon Files"
if not exist "%FROM%\unpack.py" (
  echo The folder "Moon Files" must be beside this file.
  pause
  exit /b 1
)
set "NEED=80"
if defined MOON_NEED set "NEED=%MOON_NEED%"
set "TO=%MOON_TO%"
if not defined TO for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "$s='%~d0'; $d=@(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Where-Object {$_.DeviceID -ne $s}); $h=$d | Where-Object {Test-Path ($_.DeviceID+'\Moon Manuscripts\python.ok')} | Select-Object -First 1; if(-not $h){$h=$d | Where-Object {$_.FreeSpace -gt %NEED%GB} | Sort-Object FreeSpace -Descending | Select-Object -First 1}; if($h){$h.DeviceID+'\Moon Manuscripts'}"`) do set "TO=%%D"
if not defined TO (
  echo This PC needs a disk with %NEED% GB free. Make room and double-click this file again.
  pause
  exit /b 1
)
if exist "%TO%\installed.ok" goto run
echo.
echo   Putting Moon Manuscripts on this PC: %TO%
echo   This happens once and can take up to an hour. Leave this window open.
echo   If it stops, double-click this file again and it goes on from there.
echo.
if not exist "%TO%" mkdir "%TO%"
if not exist "%TO%\python.ok" (
  "%SystemRoot%\System32\tar.exe" -xf "%FROM%\moon-00.tar" -C "%TO%" || goto bad
  echo done> "%TO%\python.ok"
)
set "PYTHONHOME="
set "PYTHONPATH="
"%TO%\python\python.exe" -X utf8 "%FROM%\unpack.py" "%FROM%" "%TO%" || goto bad
powershell -NoProfile -Command "$w=New-Object -ComObject WScript.Shell; $t=Join-Path $env:PUBLIC 'Moon Manuscripts.lnk'; $l=$w.CreateShortcut($t); $l.TargetPath='%TO%\Moon.bat'; $l.WorkingDirectory='%TO%'; $l.IconLocation='%TO%\app\moon.ico'; $l.Save(); Move-Item -Force -LiteralPath $t -Destination ([Environment]::GetFolderPath('Desktop'))"
echo.
echo   Ready. From now on use the Moon Manuscripts icon on the desktop.
:run
call "%TO%\Moon.bat"
exit /b
:bad
echo.
echo   It did not finish. Check the USB drive and double-click this file again.
pause
exit /b 1
