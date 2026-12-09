@echo off
pushd "%~dp0..\..\..\.."
"C:\veighna_studio\python.exe" -m scripts.obsidian_market.start_charts --isolation-root "%~dp0." %*
popd
