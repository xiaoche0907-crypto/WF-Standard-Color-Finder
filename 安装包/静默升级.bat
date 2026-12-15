@echo off
setlocal
if "%~1"=="" (
  set "SETUP=%~dp0输出\WF沃芙_标准色查询助手_安装包_v3.8.5.exe"
) else (
  set "SETUP=%~1"
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0静默升级.ps1" -Setup "%SETUP%"
echo.
echo 安装器退出码：%ERRORLEVEL%
pause
