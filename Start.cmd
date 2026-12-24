@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto system
".venv\Scripts\python.exe" -c "import sys,sqlite3,openpyxl,defusedxml; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  ".venv\Scripts\python.exe" app.py %*
  goto done
)
:system
py -3 -c "import sys,sqlite3,openpyxl,defusedxml; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 app.py %*
  goto done
)
python -c "import sys,sqlite3,openpyxl,defusedxml; sys.exit(sys.version_info < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python app.py %*
  goto done
)
echo Python 3.10+ with SQLite, openpyxl and defusedxml required. See README.md.
echo .venv\Scripts\python.exe -m pip install -r requirements.txt
:done
pause
