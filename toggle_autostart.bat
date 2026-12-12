@echo off
chcp 65001 >nul
set "PY_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%PY_EXE%" (
    "%PY_EXE%" "%~dp0setup_autostart.py" --toggle
) else (
    python "%~dp0setup_autostart.py" --toggle
)
echo.
pause
