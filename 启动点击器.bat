@echo off
rem ============================================================
rem  YYS auto clicker launcher (ADB background mode by default)
rem  Always uses Python 3.12 (the interpreter with all deps)
rem ============================================================
set "PY=C:\Users\1\AppData\Local\Programs\Python\Python312\python.exe"

if not exist "%PY%" (
    echo [WARN] Python 3.12 not found at default path, trying "py -3.12" ...
    set "PY=py -3.12"
)

if not exist "D:\Program Files\Netease\MuMu\nx_device\15.0\shell\adb.exe" (
    echo [WARN] MuMu adb.exe not found - background mode needs it!
)

cd /d "%~dp0"
title YYS Clicker
chcp 65001 >nul

echo ============================================================
echo   YYS auto clicker starting in 3 seconds...
echo   ADB background mode: you can minimize MuMu, mouse is free
echo   STOP: press Ctrl+C in this window
echo ============================================================
timeout /t 3 /nobreak

%PY% YYS.py

echo.
echo Program exited.
pause
