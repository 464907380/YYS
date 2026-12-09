@echo off
rem ============================================================
rem  YYS workflow web configurator (Python stdlib http server)
rem ============================================================
set "PYW=C:\Users\1\AppData\Local\Programs\Python\Python312\pythonw.exe"
if not exist "%PYW%" set "PYW=pythonw"
cd /d "%~dp0"
start "" "%PYW%" webui.py