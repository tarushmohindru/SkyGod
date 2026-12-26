@echo off
rem Starts the bar. The terminal stays minimized; close it only to force the app to end.
cd /d "%~dp0"
start "Skydive clone" /min .venv\Scripts\python.exe -m skydive %*
