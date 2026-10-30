@echo off
chcp 65001 >nul
title ZhiKuangYun Launcher
cd /d "%~dp0"

echo ============================================================
echo            ZhiKuangYun Platform Launcher
echo ============================================================
echo.

REM ---- [0/5] Detect a Python interpreter that has backend deps ----
echo [0/5] Detecting Python interpreter ...
set "PY="
for %%P in (
  "D:\zhikuangyun\.venv\Scripts\python.exe"
  "D:\software\uv\python\cpython-3.14.7-windows-x86_64-none\python.exe"
  "D:\Users\86182\miniconda3\python.exe"
) do (
    if not defined PY if exist "%%~P" (
        "%%~P" -c "import uvicorn, openai, fastembed" >nul 2>&1
        if not errorlevel 1 set "PY=%%~P"
    )
)
if not defined PY (
    for %%P in (
      "D:\Users\86182\miniconda3\python.exe"
      "D:\software\uv\python\cpython-3.14.7-windows-x86_64-none\python.exe"
    ) do (
        if not defined PY if exist "%%~P" (
            "%%~P" -c "import uvicorn" >nul 2>&1
            if not errorlevel 1 set "PY=%%~P"
        )
    )
)
if not defined PY (
    python -c "import uvicorn" >nul 2>&1
    if not errorlevel 1 set "PY=python"
)
if not defined PY (
    echo.
    echo   [ERROR] No Python interpreter with backend dependencies was found.
    echo           Please install them first:
    echo               python -m pip install -r "%~dp0backend\requirements.txt"
    echo.
    pause
    exit /b 1
)
echo       Using interpreter: %PY%

REM ---- [1/5] Release ports 8010 and 5173 if occupied ----
echo [1/5] Releasing ports 8010 / 5173 ...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8010 " ^| findstr "LISTENING"') do (
    echo       Killing old process PID=%%a on port 8010
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do (
    echo       Killing old process PID=%%a on port 5173
    taskkill /F /PID %%a >nul 2>&1
)
REM wait for the OS to actually release the sockets
timeout /t 3 /nobreak >nul

REM ---- [2/5] Start backend in a new window ----
echo [2/5] Starting backend service ^(port 8010^) ...
if not exist "%~dp0backend\data\zhikuangyun.db" (
    echo       First run detected, initializing database ...
    start /wait "ZK InitDB" cmd /c "cd /d %~dp0backend && %PY% scripts\init_db.py"
)
start "ZK Backend" cmd /k "cd /d %~dp0backend && %PY% -m uvicorn app.main:app --host 127.0.0.1 --port 8010"

echo       Waiting for backend to be ready ...
timeout /t 6 /nobreak >nul

REM ---- [3/5] Start frontend in a new window ----
echo [3/5] Starting frontend service ^(port 5173^) ...
if not exist "%~dp0frontend\node_modules" (
    echo       First run detected, installing npm dependencies, please wait ...
    start /wait "ZK NpmInstall" cmd /c "cd /d %~dp0frontend && npm install"
)
start "ZK Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"

echo       Waiting for frontend to be ready ...
timeout /t 8 /nobreak >nul

REM ---- [4/5] Health check ----
echo [4/5] Checking services ...
netstat -ano | findstr ":8010 " | findstr "LISTENING" >nul 2>&1 && (echo       Backend  OK  http://127.0.0.1:8010) || (echo       Backend  FAILED - check the "ZK Backend" window for errors)
netstat -ano | findstr ":5173 " | findstr "LISTENING" >nul 2>&1 && (echo       Frontend OK  http://localhost:5173) || (echo       Frontend FAILED - check the "ZK Frontend" window for errors)

REM ---- [5/5] Open browser ----
echo [5/5] Opening browser ...
start "" http://localhost:5173

echo.
echo ============================================================
echo   All services started.
echo   Backend window : "ZK Backend"   http://127.0.0.1:8010
echo   Frontend window: "ZK Frontend"  http://localhost:5173
echo   Login: admin / admin123
echo.
echo   To stop all services: double-click stop.bat
echo ============================================================
echo.
pause
