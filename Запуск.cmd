@echo off
setlocal
pushd "%~dp0"
set PYTHONUTF8=1
python.exe -c "import sys, tkinter; assert sys.version_info >= (3, 10)" >nul 2>&1
if errorlevel 1 (
    py.exe -3 -B main.py
) else (
    python.exe -B main.py
)
if errorlevel 1 pause
popd

