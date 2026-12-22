@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (python builder_gui.py) else (py -3 builder_gui.py)
if errorlevel 1 pause
