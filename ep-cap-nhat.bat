@echo off
chcp 65001 >nul
title Youtube Suite AI TA - ep cap nhat
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=3072; Invoke-WebRequest https://youtubesuiteta.github.io/cap-nhat.ps1 -OutFile $env:TEMP\yts-cap-nhat.ps1 -UseBasicParsing"
powershell -NoProfile -ExecutionPolicy Bypass -File "%TEMP%\yts-cap-nhat.ps1"
pause
