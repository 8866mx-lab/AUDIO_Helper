@echo off
chcp 65001 >nul
echo ========================================
echo 语音助手项目 - 首次安装
echo ========================================
echo.

echo [1/3] 检查 Python 安装...
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ 未找到 Python，请先安装 Python 3.8+
    echo 下载地址: https://www.python.org/downloads/
    pause
    exit /b 1
) else (
    python --version
)

echo.
echo [2/3] 安装 Python 依赖...
pip install -r requirements.txt

echo.
echo [3/3] 安装前端依赖...
cd frontend
call npm install
cd ..

echo.
echo ========================================
echo ✅ 安装完成！
echo ========================================
echo.
echo 接下来你可以：
echo 1. 运行 start-all.bat 启动完整系统
echo 2. 或分别运行 start-backend.bat 和 start-frontend.bat
echo.
pause
