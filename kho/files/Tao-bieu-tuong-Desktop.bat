@echo off
rem Tao 2 bieu tuong ngoai Desktop tro vao YoutubeSuiteAI.exe trong thu muc nay.
cd /d "%~dp0"
if not exist "%~dp0YoutubeSuiteAI.exe" (
  echo Khong thay YoutubeSuiteAI.exe canh tep nay. Hay giai nen ca thu muc roi chay lai.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d = (Resolve-Path '.').Path; $desk = [Environment]::GetFolderPath('Desktop'); $w = New-Object -ComObject WScript.Shell;" ^
  "$a = $w.CreateShortcut((Join-Path $desk 'Youtube Suite.lnk')); $a.TargetPath = (Join-Path $d 'YoutubeSuiteAI.exe'); $a.WorkingDirectory = $d; $a.Save();" ^
  "$b = $w.CreateShortcut((Join-Path $desk 'Youtube Suite Web.lnk')); $b.TargetPath = (Join-Path $d 'YoutubeSuiteAI.exe'); $b.Arguments = '--web --ngam'; $b.WorkingDirectory = $d; $b.Save();"
if errorlevel 1 (
  echo Khong tao duoc bieu tuong.
) else (
  echo Da tao 2 bieu tuong ngoai Desktop: "Youtube Suite" va "Youtube Suite Web".
)
pause
