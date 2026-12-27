@echo off
cd /d "%~dp0"
python SkylineFlightBridge.py --open
if errorlevel 1 pause
