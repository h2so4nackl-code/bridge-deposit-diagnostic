@echo off
setlocal
cd /d "%~dp0"
where py.exe >nul 2>nul
if errorlevel 1 goto python
py -3 bridge_deposit.py doctor
exit /b %errorlevel%
:python
python.exe bridge_deposit.py doctor
exit /b %errorlevel%
