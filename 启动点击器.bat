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
echo   YYS auto clicker (ADB background: minimize MuMu, mouse free)
echo   STOP: press Ctrl+C in this window
echo ============================================================
set "RUN_MIN="
set /p RUN_MIN=Run for how many minutes? (Enter = 120 min default): 
set "ARGS="
if not "%RUN_MIN%"=="" set "ARGS=--minutes %RUN_MIN%"

echo Starting in 3 seconds...
timeout /t 3 /nobreak

%PY% YYS.py %ARGS%

echo.
echo Program exited.
pause
