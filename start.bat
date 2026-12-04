@echo off
setlocal
cd /d "%~dp0"

if not exist .venv (
  python -m venv .venv || goto :error
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt || goto :error

if not exist frontend\dist\index.html (
  where npm >nul 2>nul
  if errorlevel 1 (
    echo npm not found: the API will run without the web interface. Install Node.js 18+ and re-run.
  ) else (
    pushd frontend
    call npm install --no-audit --no-fund || goto :error
    call npm run build || goto :error
    popd
  )
)

if not exist .env copy .env.example .env >nul
if "%PORT%"=="" set PORT=8000
echo MAACS is starting on http://localhost:%PORT%
uvicorn backend.app.main:app --host 0.0.0.0 --port %PORT%
goto :eof

:error
echo Setup failed. See the messages above.
exit /b 1
