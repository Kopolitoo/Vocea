@echo off
rem Lance Vocea sans fenêtre (icône dans la zone de notification)
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" -m vocea
