@echo off
rem Starts CampusLoop on this PC: backend on http://localhost:8000, site on http://localhost:3000
rem Needs Python 3.11+ and Node 20+ installed. The first run installs packages (a few minutes).
cd /d "%~dp0"

if not exist campusloop-backend\.env copy campusloop-backend\.env.example campusloop-backend\.env >nul
if not exist campusloop-backend\.venv (
  echo Setting up the backend...
  python -m venv campusloop-backend\.venv
  campusloop-backend\.venv\Scripts\python -m pip install -r campusloop-backend\requirements-dev.txt
)
if not exist campusloop-frontend\node_modules (
  echo Setting up the site...
  pushd campusloop-frontend && call npm install && popd
)

start "CampusLoop backend" cmd /k "cd /d %~dp0campusloop-backend && .venv\Scripts\python -m uvicorn app.main:app --port 8000"
start "CampusLoop site" cmd /k "cd /d %~dp0campusloop-frontend && npx next dev -p 3000"

echo Waiting for the backend, then setting the demo clock to 9:16 PM so Flash Deals are live...
:wait
timeout /t 3 >nul
curl -s -o nul -X POST http://localhost:8000/api/v1/admin/clock -H "X-Demo-User: rahul" -H "content-type: application/json" -d "{\"time\":\"21:16\"}" || goto wait

start http://localhost:3000
echo CampusLoop is running at http://localhost:3000  (close the two windows to stop it)
