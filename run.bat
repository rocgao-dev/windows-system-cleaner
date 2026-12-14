@echo off
REM 本文件以 GBK(936) 编码保存，勿用 UTF-8 另存，否则中文菜单会乱码
chcp 936 >nul 2>&1
setlocal EnableExtensions
title Windows 系统清理工具 v3.0

REM ============================================================
REM  自动提权：非管理员时以管理员身份重启本脚本（保留原有参数）
REM ============================================================
net session >nul 2>&1
if %errorLevel% neq 0 (
    if "%~1"=="" (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs" >nul 2>&1
    ) else (
        powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%*' -Verb RunAs" >nul 2>&1
    )
    exit /b
)

cd /d "%~dp0"
set "REPORT=cleaner_last.txt"

REM ============================================================
REM  查找 Python：优先 PATH，其次常见安装位置
REM ============================================================
set "PY="
for /f "delims=" %%i in ('where python 2^>nul') do (
    if not defined PY set "PY=%%i"
)
if not defined PY (
    for %%p in (
        "C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe"
        "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe"
        "C:\Python313\python.exe"
        "C:\Python312\python.exe"
    ) do (
        if not defined PY if exist %%p set "PY=%%~p"
    )
)
if not defined PY (
    echo.
    echo   [错误] 未找到 Python。请安装 Python 3.8+ 并加入 PATH。
    echo.
    pause
    exit /b 1
)

REM ============================================================
REM  静默模式：run.bat auto / preview
REM    适合桌面快捷方式、计划任务、其它脚本调用
REM ============================================================
if /i "%~1"=="auto" goto AUTO_SAFE
if /i "%~1"=="preview" goto RUN_PREVIEW
if /i "%~1"=="standard" goto RUN_STANDARD
if /i "%~1"=="deep" goto RUN_DEEP

:MENU
cls
echo ============================================================
echo   Windows 系统清理工具 v3.0
echo ============================================================
echo.
echo    [1] 一键清理          安全档：临时文件/浏览器缓存/回收站
echo    [2] 标准清理          安全档 + 系统日志 + 更新下载包
echo    [3] 深度清理          再含还原点/Windows.old（需输入 DEEP）
echo.
echo    [4] 预览能清多少      只统计，不删除任何文件
echo    [5] 清理项目清单      查看三档各含哪些模块
echo    [6] 迁移下载目录到 D 盘
echo.
echo    [0] 退出
echo.
echo ============================================================
echo    安全护栏：联接穿透防护 / 系统与个人目录保护 / 1 天时间阈值
echo ============================================================
echo.
set "choice="
set /p choice="请选择 [0-6]: "

if "%choice%"=="1" goto RUN_SAFE
if "%choice%"=="2" goto RUN_STANDARD
if "%choice%"=="3" goto RUN_DEEP
if "%choice%"=="4" goto RUN_PREVIEW
if "%choice%"=="5" goto LIST_ALL
if "%choice%"=="6" goto DL_MIGRATE
if "%choice%"=="0" goto END
echo.
echo   无效选择，请重试
timeout /t 2 >nul
goto MENU

REM ============================================================
REM  1. 一键清理（安全档，无确认）
REM ============================================================
:RUN_SAFE
cls
echo.
echo   正在执行安全档清理（不改变任何系统状态）...
echo.
if exist "%REPORT%" del /q "%REPORT%" >nul 2>&1
"%PY%" cleaner.py --profile safe --no-confirm --report "%REPORT%"
echo.
echo   详细报告：%REPORT%
echo   运行日志：cleaner.log
echo.
pause
goto MENU

:AUTO_SAFE
"%PY%" cleaner.py --profile safe --quiet --no-confirm --report "%REPORT%"
exit /b %errorLevel%

REM ============================================================
REM  2. 标准清理
REM ============================================================
:RUN_STANDARD
cls
echo.
echo   标准档 = 安全档 + 系统日志 + 更新下载包 + WPS 备份与历史
echo   会丢掉系统诊断日志和 WPS 可恢复副本，系统功能不受影响。
echo.
set "ok="
set /p ok="确认执行？(Y/N): "
if /i not "%ok%"=="Y" (
    echo   已取消
    timeout /t 1 >nul
    goto MENU
)
echo.
"%PY%" cleaner.py --profile standard --no-confirm --report "%REPORT%"
echo.
echo   详细报告：%REPORT%
echo.
pause
goto MENU

REM ============================================================
REM  3. 深度清理（Python 侧还会再要一次 DEEP）
REM ============================================================
:RUN_DEEP
cls
echo.
echo   ==========================================================
echo    警告：深度档会删除系统还原点、Windows.old 与 WinSxS 组件。
echo    删除后无法回滚系统更新，出问题将失去"恢复到上个版本"的能力。
echo   ==========================================================
echo.
set "ok="
set /p ok="仍要继续？输入 YES 确认: "
if /i not "%ok%"=="YES" (
    echo   已取消
    timeout /t 1 >nul
    goto MENU
)
echo.
"%PY%" cleaner.py --profile deep --no-confirm --report "%REPORT%"
echo.
echo   详细报告：%REPORT%
echo.
pause
goto MENU

REM ============================================================
REM  4. 预览
REM ============================================================
:RUN_PREVIEW
cls
echo.
echo   预览模式：只统计可清理的空间，不删除任何文件。
echo.
"%PY%" cleaner.py --dry-run --profile safe
echo.
pause
goto MENU

REM ============================================================
REM  5. 清单
REM ============================================================
:LIST_ALL
cls
"%PY%" cleaner.py --list-profiles
pause
goto MENU

REM ============================================================
REM  6. 下载目录迁移
REM ============================================================
:DL_MIGRATE
cls
echo.
echo   把系统默认下载路径迁移到 D 盘：
echo     源：C:\Users\Administrator\Downloads
echo     目标：D:\Users\Administrator\Downloads
echo.
echo   已有下载文件会被移动到新路径。
echo.
set "ok="
set /p ok="确认执行？(Y/N): "
if /i not "%ok%"=="Y" (
    echo   已取消
    timeout /t 1 >nul
    goto MENU
)
echo.
"%PY%" cleaner.py --only dl_migrate --no-confirm
echo.
echo   提示：请重新打开"此电脑"或资源管理器查看新的下载路径。
echo.
pause
goto MENU

:END
endlocal
exit /b
