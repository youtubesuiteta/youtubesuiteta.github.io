@echo off
rem Mo Youtube Suite AI: tu kiem ban moi, cap nhat roi mo app.
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set YTS_QUA_CAP_NHAT=1
title Youtube Suite AI - kiem tra ban moi
"%~dp0python\python.exe" -I "%~dp0cap_nhat.py"
timeout /t 2 /nobreak >nul
