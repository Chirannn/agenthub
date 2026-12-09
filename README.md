# AgentHub — Autonomous Multi-Agent AI Studio

AgentHub is a self-contained, multi-agent AI collaboration platform built with **FastAPI**, **LangGraph**, **SQLite**, and **React + TypeScript**. It runs locally out of the box with **zero external database or broker dependencies** — no PostgreSQL, pgvector, Redis, or Docker required.

## Core Architecture

- **9 Specialized Agents**: `manager`, `planner`, `research`, `analysis`, `coding`, `writing`, `verification`, `memory`, and `tools` orchestrated via LangGraph parallel dependency waves with human-in-the-loop approval gates.
- **Persistent SQLite Storage**: WAL-mode SQLite with foreign keys enabled, SQLite-backed LangGraph checkpointing (`langgraph_checkpoints` / `langgraph_writes`), and online backup/restore.
- **Local Semantic Retrieval**: Stores embeddings in SQLite and performs local cosine similarity search with automatic lexical fallback when embeddings are unavailable.
- **In-Process Async Runtime**:
  - `LocalAsyncCache`: Bounded LRU + TTL in-memory cache.
  - `LocalTaskQueue`: Bounded-concurrency asyncio worker queue with exponential backoff retries and deduplication *(note: in-process queue items are not durable across application restarts)*.
  - `LocalEventBus`: In-process pub/sub event bus powering real-time WebSocket streams (`/api/v1/ws/monitor` and `/api/v1/ws/tasks/{task_id}`).
- **Obsidian Studio UI**: Modern dark/light React interface with an AI Workspace launchpad, live execution trace drawer, and system telemetry dashboard.

---

## Requirements

- **Python** 3.11+
- **Node.js** 18+ and **npm**
- At least one **AI Provider API Key** (Google Gemini or Groq)

---

## Quick Start (One-Command Dev Startup)

### 1. Clone and Configure

```bash
git clone https://github.com/<your-username>/agenthub.git
cd agenthub
cp .env.example .env
```

Edit `.env` and set:
- `APP_SECRET_KEY` (generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`)
- `GEMINI_API_KEY` (from [Google AI Studio](https://aistudio.google.com/)) and/or `GROQ_API_KEY` (from [Groq Console](https://console.groq.com/))

### 2. Run

**Windows (PowerShell):**
```powershell
.\start_dev.ps1
```

**Linux / macOS:**
```bash
chmod +x start_dev.sh
./start_dev.sh
```

Open **http://localhost:5173** in your browser. API docs are at **http://localhost:8000/docs**.

---

## Manual Setup Instructions

### Backend (Windows PowerShell)
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\init_db.py
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Backend (Linux / macOS)
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python scripts/init_db.py
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Frontend (All Platforms)
```bash
cd frontend
npm install
npm run dev
```

---

## Database Management (Backup, Restore & PostgreSQL Migration)

### Backup & Restore SQLite
```bash
# Create an online backup in data/backups/
python backend/scripts/backup_db.py --backup

# Restore from a backup file
python backend/scripts/backup_db.py --restore data/backups/agenthub_20261209_120000.db
```

### Migrating Existing PostgreSQL Data to SQLite
If you have an existing PostgreSQL AgentHub database, you can migrate users, tasks, memory records, and workflow history without modifying or deleting your old database:
```bash
pip install psycopg[binary]
python backend/scripts/migrate_postgres_to_sqlite.py --source-url postgresql+psycopg://user:password@localhost:5432/agenthub
```

---

## Troubleshooting

- **`APP_SECRET_KEY must not use the example placeholder value`**: Replace `APP_SECRET_KEY` in `.env` with a random 32+ character string.
- **`SQLite database is locked`**: Increase `SQLITE_BUSY_TIMEOUT_MS` in `.env` (default `10000`). Ensure only one uvicorn worker writes to the SQLite file.
- **AI provider shows `unconfigured`**: Add `GEMINI_API_KEY` or `GROQ_API_KEY` in `.env` and restart the backend, or configure it via **Model Center** in the UI.
- **Port 8000 or 5173 already in use**: Stop any existing uvicorn/vite processes or change the port flags.

## Known Limitations

- The `LocalTaskQueue` runs in-process using `asyncio` workers and is **not durable across application restarts** (in-flight LangGraph workflows are still checkpointed to SQLite and recovered on startup).
- Multi-node horizontal scaling is not supported with local SQLite + in-process event bus.
