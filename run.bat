@echo off
cd /d "%~dp0"
pythonw app.py
if errorlevel 1 (
  echo Codex Archive Manager failed to start.
  python app.py
  pause
)
