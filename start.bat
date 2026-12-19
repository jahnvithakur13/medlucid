@echo off
REM One-command start: builds the UI, sets up Python, seeds demo data, serves everything on http://127.0.0.1:8000
cd /d "%~dp0frontend"
if not exist dist\index.html (
  call npm install || goto :err
  call npm run build || goto :err
)
cd /d "%~dp0backend"
if not exist venv\Scripts\python.exe python -m venv venv || goto :err
venv\Scripts\python.exe -m pip install -q -r requirements.txt || goto :err
if not exist .env (
  copy .env.example .env >nul
  for /f %%s in ('venv\Scripts\python.exe -c "import secrets;print(secrets.token_hex(32))"') do powershell -NoProfile -Command "(Get-Content .env) -replace 'replace_this_with_a_real_random_secret','%%s' | Set-Content .env"
)
if not exist medlucid.db venv\Scripts\python.exe seed_demo.py
echo.
echo Open http://127.0.0.1:8000   (API docs: http://127.0.0.1:8000/docs)
venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
goto :eof
:err
echo Setup failed. See the error above.
pause
