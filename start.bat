@echo off
setlocal
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
if not exist .venv\Scripts\python.exe goto error
.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r backend\requirements.txt
if errorlevel 1 goto error
echo Open http://127.0.0.1:18084/
.venv\Scripts\python.exe start.py
if not errorlevel 1 exit /b
:error
echo Check Python installation, dependency downloads and port 18084.
pause
