@echo off
rem ============================================================
rem  YYS workflow web configurator (Python stdlib http server)
rem ============================================================
set "PY=C:\Users\1\AppData\Local\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=py -3.12"
cd /d "%~dp0"
start "YYS WebUI" "%PY%" webui.py
echo Web configurator starting at http://127.0.0.1:8765 ...
echo (browser will open automatically; close the YYS WebUI window to quit)
timeout /t 3 /nobreak >nul