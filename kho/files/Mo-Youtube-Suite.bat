@echo off
rem Mo Youtube Suite AI: tu kiem ban moi, cap nhat roi mo app.
rem Ca than lenh nam trong mot khoi ( ) de cmd doc het truoc khi chay: bo cap nhat thay chinh tep nay cung khong loi.
(
  chcp 65001 >nul
  cd /d "%~dp0"
  set PYTHONIOENCODING=utf-8
  set YTS_QUA_CAP_NHAT=1
  title Youtube Suite AI - kiem tra ban moi
  if exist "%~dp0python\pythonw.exe" (start "" "%~dp0python\pythonw.exe" -I "%~dp0cap_nhat.py") else ("%~dp0python\python.exe" -I "%~dp0cap_nhat.py")
  exit /b
)
