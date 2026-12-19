@echo off
REM Dev mode with hot reload: run start.bat first (in another window) so the API is on port 8000.
cd /d "%~dp0frontend"
if not exist node_modules call npm install
call npm run dev
