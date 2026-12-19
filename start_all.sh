#!/usr/bin/env bash
# Starts the registry service (8001) and MedLucid (8000) together. Ctrl+C stops both.
set -e
cd "$(dirname "$0")"
PY=backend/venv/bin/python
[ -x "$PY" ] || { echo "backend/venv not found - create it first (python3 -m venv backend/venv && backend/venv/bin/pip install -r backend/requirements.txt)"; exit 1; }

# First run on a new machine: create registry keys and point MedLucid at the registry
if [ ! -f registry_service/.env ]; then
  K1=$($PY -c "import secrets;print(secrets.token_hex(24))"); K2=$($PY -c "import secrets;print(secrets.token_hex(24))")
  printf 'REGISTRY_API_KEY=%s\nREGISTRY_ADMIN_KEY=%s\n' "$K1" "$K2" > registry_service/.env
  grep -q '^NMC_VERIFY_URL' backend/.env 2>/dev/null || printf 'NMC_VERIFY_URL=http://127.0.0.1:8001/verify\nNMC_VERIFY_KEY=%s\n' "$K1" >> backend/.env
fi
[ -f frontend/dist/index.html ] || (cd frontend && npm install && npm run build)

pkill -f "uvicorn registry_service.main" 2>/dev/null || true
pkill -f "uvicorn app.main" 2>/dev/null || true
sleep 1
$PY -m uvicorn registry_service.main:app --port 8001 > /tmp/registry.log 2>&1 &
R=$!
(cd backend && venv/bin/python -m uvicorn app.main:app --port 8000 > /tmp/medlucid.log 2>&1) &
M=$!
trap 'kill $R $M 2>/dev/null; exit 0' INT TERM
sleep 5
echo "Registry service : http://127.0.0.1:8001/docs"
echo "MedLucid         : http://127.0.0.1:8000"
echo "Logs: /tmp/medlucid.log  /tmp/registry.log   (Ctrl+C to stop both)"
wait
