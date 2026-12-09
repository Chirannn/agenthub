#!/usr/bin/env bash
# AgentHub One-Command Development Startup (Linux / macOS)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -f ".env" ]; then
  cp .env.example .env
  echo "Created .env from .env.example. Remember to add your GEMINI_API_KEY or GROQ_API_KEY."
fi

# 1. Backend virtual environment & dependencies
VENV_DIR="$ROOT_DIR/backend/venv"
if [ ! -d "$VENV_DIR" ]; then
  echo "Creating Python virtual environment..."
  python3 -m venv "$VENV_DIR"
fi

echo "Installing backend dependencies..."
"$VENV_DIR/bin/python" -m pip install -q -r "$ROOT_DIR/backend/requirements.txt"

echo "Initializing SQLite database..."
"$VENV_DIR/bin/python" "$ROOT_DIR/backend/scripts/init_db.py"

# 2. Frontend dependencies
if [ ! -d "$ROOT_DIR/frontend/node_modules" ]; then
  echo "Installing frontend dependencies..."
  (cd "$ROOT_DIR/frontend" && npm install)
fi

# 3. Start Backend & Frontend
echo "Starting AgentHub Backend (http://localhost:8000) and Frontend (http://localhost:5173)..."
(cd "$ROOT_DIR/backend" && "$VENV_DIR/bin/python" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload) &
BACKEND_PID=$!

trap 'kill "$BACKEND_PID" 2>/dev/null || true' EXIT

cd "$ROOT_DIR/frontend"
npm run dev
