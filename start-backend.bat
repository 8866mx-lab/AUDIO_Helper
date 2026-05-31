@echo off
cd /d "%~dp0"
chcp 65001 >nul

echo ========================================
echo Voice Assistant Backend
echo ========================================

if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
) else if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
)

echo.
echo Free port 8000 if occupied...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%p >nul 2>&1
)

echo.
echo Starting server...
set PYTHONUTF8=1
python main.py

pause
