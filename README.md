# AegisSupport — Autonomous AI Customer Support SaaS

Multi-tenant autonomous AI customer support platform built with **FastAPI**, **PostgreSQL + pgvector**, **Redis**, **LangGraph**, and **React + TypeScript**.

## Documentation (Phase 0)

- [Product Requirements](docs/PRODUCT_REQUIREMENTS.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Database Design](docs/DATABASE_DESIGN.md)
- [Autonomous Agent Design](docs/AGENT_DESIGN.md)
- [API Design](docs/API_DESIGN.md)
- [Security Design](docs/SECURITY_DESIGN.md)
- [Implementation Roadmap](docs/IMPLEMENTATION_ROADMAP.md)
- [Development Plan (post-MVP to production)](docs/DEVELOPMENT_PLAN.md)
- [Form Autofill Extension](docs/FORM_AUTOFILL.md)

## Quick Start (Docker Compose)

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Start PostgreSQL (`pgvector`), Redis, FastAPI backend, background worker, and Vite frontend:
   ```bash
   docker compose up --build
   ```
3. Verify services:
   - Frontend: http://localhost:5173
   - Backend Liveness: http://localhost:8000/api/v1/health
   - Backend Readiness: http://localhost:8000/api/v1/health/ready

## Local Development & Tests

### Backend (Python)
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
ruff check app tests
pytest
```

### Live LLM + RAG check (real Groq)
The unit tests use a stub LLM. To verify the real provider and citations, put
`GROQ_API_KEY` in `backend/.env`, restart the API, then run:

```bash
cd backend
.venv\Scripts\python.exe smoke_groq_live.py
```

The script indexes a refund policy in one throwaway org and asserts a cited
30-day answer, then checks that an org with no knowledge is escalated instead of
inventing a policy. If your machine uses TLS inspection (antivirus or a
corporate proxy), generate a CA bundle first:

```powershell
powershell -ExecutionPolicy Bypass -File .\make_ca_bundle.ps1
```

Add the printed `LLM_CA_BUNDLE=...` line to `backend/.env` and restart the API.
Certificate verification remains enabled.

### Frontend (React + Vite)
```bash
cd frontend
npm install
npm run lint
npm test
npm run build
```
