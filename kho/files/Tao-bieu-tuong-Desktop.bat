@echo off
rem Tao bieu tuong "Youtube Suite AI TA" ngoai Desktop, mo qua Mo-Youtube-Suite.bat (tu cap nhat roi mo app).
cd /d "%~dp0"
if not exist "%~dp0Mo-Youtube-Suite.bat" (
  echo Khong thay Mo-Youtube-Suite.bat canh tep nay. Hay giai nen ca thu muc roi chay lai.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$d = (Resolve-Path '.').Path; $desk = [Environment]::GetFolderPath('Desktop'); $w = New-Object -ComObject WScript.Shell;" ^
  "$a = $w.CreateShortcut((Join-Path $desk 'Youtube Suite AI TA.lnk')); $a.TargetPath = (Join-Path $d 'Mo-Youtube-Suite.bat'); $a.WorkingDirectory = $d; $a.IconLocation = (Join-Path $d 'YoutubeSuiteAI.exe') + ',0'; $a.WindowStyle = 7; $a.Save();"
if errorlevel 1 (
  echo Khong tao duoc bieu tuong.
) else (
  echo Da tao bieu tuong "Youtube Suite AI TA" ngoai Desktop. Tu nay bam bieu tuong do de mo app - app tu cap nhat.
)
pause
