@echo off
rem Bat cong cu "ChatGPT tu dong" (chay ngam, cong 8773) va Youtube Suite (chay ngam), roi mo bang dieu khien.
cd /d "%~dp0"
set "PYW=%~dp0python\pythonw.exe"
if not exist "%PYW%" set "PYW=%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"
if not exist "%PYW%" (
  echo Khong thay Python: thieu thu muc "python" canh tep nay.
  pause
  exit /b 1
)
start "" "%PYW%" "%~dp0chatgpt-tu-dong\chatgpt_tu_dong.py"
if exist "%~dp0YoutubeSuiteAI.exe" start "" "%~dp0YoutubeSuiteAI.exe" --web --ngam
timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:8772/app"
