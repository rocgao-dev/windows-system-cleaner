@echo off
title Windows Cleaner v2.3

REM ===== 自动提权 =====
net session >nul 2>&1
if %errorLevel% neq 0 (
    PowerShell -Command "Start-Process '%~f0' -Verb RunAs" >nul 2>&1
    exit /b
)

cd /d "%~dp0"

:MENU
cls
echo ============================================================
echo   Windows 系统清理工具 v2.3
echo ============================================================
echo.
echo   [1] 一键清理系统垃圾
echo   [2] 查看可用清理模块
echo   [3] 迁移下载路径到D盘
echo   [0] 退出
echo.
echo ============================================================
set /p choice="请选择 [0-3]: "

if "%choice%"=="1" goto CLEAN
if "%choice%"=="2" goto LIST_MODULES
if "%choice%"=="3" goto DL_MIGRATE
if "%choice%"=="0" goto END
echo 无效选择，请重试
timeout /t 2 >nul
goto MENU

:CLEAN
echo.
echo --- 一键清理系统垃圾 ---
echo.
for /f %%a in ('PowerShell -NoProfile -Command "(Get-PSDrive C).Free"') do set before=%%a
PowerShell -NoProfile -Command "$b=[double]%before%; Write-Host ('Before: {0:N2} GB' -f ($b/1GB))"
echo.
python cleaner.py --no-confirm
echo.
for /f %%a in ('PowerShell -NoProfile -Command "(Get-PSDrive C).Free"') do set after=%%a
PowerShell -NoProfile -Command "$b=[double]%before%; $a=[double]%after%; Write-Host ('Before: {0:N2} GB  After: {1:N2} GB  Freed: +{2:N2} GB' -f ($b/1GB), ($a/1GB), (($a-$b)/1GB))"
echo.
echo Done. Log: cleaner.log
echo.
pause
goto MENU

:DL_MIGRATE
echo.
echo --- 迁移下载路径到D盘 ---
echo.
echo 将把系统默认下载路径从:
echo   C:\Users\Administrator\Downloads
echo 迁移到:
echo   D:\Users\Administrator\Downloads
echo.
echo 已有的下载文件将自动移动到新路径。
echo.
set /p confirm="确认执行？(Y/N): "
if /i not "%confirm%"=="Y" (
    echo 已取消
    timeout /t 2 >nul
    goto MENU
)
echo.
python cleaner.py --only dl_migrate --no-confirm
echo.
echo 提示: 请重新打开"此电脑"或资源管理器以查看新的下载路径。
echo.
pause
goto MENU

:LIST_MODULES
echo.
python cleaner.py --list-modules
echo.
pause
goto MENU

:END
exit /b
