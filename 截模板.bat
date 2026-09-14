@echo off
rem Template capture tool: takes one screenshot, drag a rect to save it as template.
rem Usage: capture_template.bat [template name]
set "PY=C:\Users\1\AppData\Local\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=py -3.12"
cd /d "%~dp0"
title YYS Template Capture
%PY% capture_template.py %*
echo.
pause
