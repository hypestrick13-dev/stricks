@echo off
title Stricks
cd /d "%~dp0"
set PY=py -3
py -3 --version >nul 2>&1 || set PY=python
if not exist .venv\Scripts\python.exe (
  echo First run: setting up. This takes a minute or two.
  %PY% -m venv .venv || goto fail
  .venv\Scripts\python.exe -m pip install --quiet --disable-pip-version-check numpy pandas tzdata || goto fail
)
.venv\Scripts\python.exe run.py
pause
exit /b
:fail
echo Setup did not finish. Check your internet, then run this again.
pause
