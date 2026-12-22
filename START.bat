@echo off
rem BurstBuster launcher: first run sets up Python packages, then opens the app.
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo First run: setting up. This takes a few minutes and needs internet once.
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if errorlevel 1 (
    echo Could not create the Python environment. Install Python 3.11 or newer from python.org and try again.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info < (3, 11))"
  if errorlevel 1 (
    echo BurstBuster needs Python 3.11 or newer. Install it from python.org and run START.bat again.
    rmdir /s /q .venv
    pause
    exit /b 1
  )
)

rem The copy in .venv is written only after a complete install, so a setup that was interrupted is finished
rem on the next start, and an update that needs newer packages gets them.
fc /b requirements.txt .venv\requirements-installed.txt >nul 2>nul
if errorlevel 1 (
  echo Installing packages. This can take a few minutes.
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
  if errorlevel 1 (
    echo Installing packages failed. See the messages above, then run START.bat again.
    rem without a working pip only a fresh start helps
    ".venv\Scripts\python.exe" -m pip --version >nul 2>nul || rmdir /s /q .venv
    pause
    exit /b 1
  )
  copy /y requirements.txt .venv\requirements-installed.txt >nul
)

rem Downloads the AI models once (hash-checked); does nothing if they are already there.
".venv\Scripts\python.exe" -c "from burstbuster.models import ensure_models; ensure_models(print)"
if errorlevel 1 (
  echo Downloading the models failed. Check your internet connection and run START.bat again.
  pause
  exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" -m burstbuster
