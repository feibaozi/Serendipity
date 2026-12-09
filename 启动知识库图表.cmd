@echo off
setlocal
pushd "%~dp0" || exit /b 1
title Obsidian - Serendipity Charts
"C:\veighna_studio\python.exe" -m scripts.obsidian_market.start_charts
if not errorlevel 1 exit /b 0
pause
exit /b 1
