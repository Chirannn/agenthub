# Contributing to AgentHub

Thank you for contributing to AgentHub!

## Local Development Setup

AgentHub runs self-contained with only **Python 3.11+**, **Node.js 18+**, and an AI provider API key (Gemini or Groq). No Docker, PostgreSQL, or Redis is required.

1. Fork and clone the repository.
2. Copy `.env.example` to `.env` and set a random `APP_SECRET_KEY` plus your `GEMINI_API_KEY` or `GROQ_API_KEY`.
3. Run the development startup script:
   - Windows: `.\start_dev.ps1`
   - Linux/macOS: `./start_dev.sh`

## Running Tests

### Backend
```bash
cd backend
pytest
```

### Frontend
```bash
cd frontend
npm run build
npm test
```

## Security & PR Checklist

- Never commit `.env` files, API keys, tokens, or `data/*.db` files.
- Ensure all new endpoints enforce authentication and user/tenant isolation.
- Run both backend (`pytest`) and frontend (`npm run build && npm test`) before opening a pull request.
