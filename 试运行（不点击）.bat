@echo off
rem Dry-run: screenshot + template matching only, NO real clicks. Ctrl+C to stop.
set "PY=C:\Users\1\AppData\Local\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=py -3.12"
cd /d "%~dp0"
title YYS Clicker - DRY RUN
%PY% YYS.py --dry-run
echo.
echo Dry-run finished.
pause
