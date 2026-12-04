@echo off
rem Mo mot Chrome RIENG cho Youtube Suite (ho so luu o data\chrome_rieng canh tep nay).
rem Dang nhap ChatGPT mot lan la giu; khong dung chung voi Chrome hang ngay.
rem Co cong dieu khien 9333 (chi tren may nay) de cong cu "ChatGPT tu dong" dung chung Chrome nay.
cd /d "%~dp0"
set "CHROME=C:\Program Files\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" (
  echo Khong tim thay Google Chrome tren may nay.
  pause
  exit /b 1
)
start "" "%CHROME%" --user-data-dir="%~dp0data\chrome_rieng" --remote-debugging-port=9333 --remote-allow-origins=http://127.0.0.1 --no-first-run --no-default-browser-check --disable-backgrounding-occluded-windows --disable-renderer-backgrounding --disable-background-timer-throttling --disable-features=CalculateNativeWinOcclusion "https://chatgpt.com/"
