@echo off
setlocal
cd /d "%~dp0"
".venv\Scripts\python.exe" live_lab.py
if errorlevel 1 pause
