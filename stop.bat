@echo off
chcp 65001 >nul
title ZhiKuangYun Stop
echo ============================================================
echo            Stopping ZhiKuangYun Services
echo ============================================================
echo.

set FOUND=0

for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8010 " ^| findstr "LISTENING"') do (
    echo Stopping backend process PID=%%a ^(port 8010^)
    taskkill /F /PID %%a >nul 2>&1
    set FOUND=1
)
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5173 " ^| findstr "LISTENING"') do (
    echo Stopping frontend process PID=%%a ^(port 5173^)
    taskkill /F /PID %%a >nul 2>&1
    set FOUND=1
)

if "%FOUND%"=="0" echo No running services found on port 8010 / 5173.

echo.
echo All services stopped.
echo.
pause
