@echo off
rem Lance Vocea avec le journal affiché dans la console (pour régler / diagnostiquer)
cd /d "%~dp0"
".venv\Scripts\python.exe" -m vocea --console
pause
