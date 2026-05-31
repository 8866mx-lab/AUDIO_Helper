@echo off
cd /d "%~dp0"
chcp 65001 >nul

echo ========================================
echo Voice Assistant Full Stack
echo ========================================

echo [1/2] Backend port 8000...
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":8000" ^| findstr "LISTENING"') do taskkill /F /PID %%p >nul 2>&1

if exist ".venv\Scripts\activate.bat" (
    start "backend" cmd /k "cd /d %~dp0 && call .venv\Scripts\activate.bat && set PYTHONUTF8=1 && python main.py"
) else (
    start "backend" cmd /k "cd /d %~dp0 && set PYTHONUTF8=1 && python main.py"
)

timeout /t 3 >nul

echo [2/2] Frontend port 5175...
start "frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

echo.
echo Backend:  http://localhost:8000
echo Frontend: http://localhost:5175
echo Docs:     http://localhost:8000/docs
pause
