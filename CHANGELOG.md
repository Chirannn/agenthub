# Changelog

All notable changes across the development phases of **AgentHub** are documented here.

## Phase 10 — Final Product Validation, Autonomous QA & Release Certification
- **RBAC Consistency & Bug Fixes**: Updated `/api/v1/evaluations` and `/api/v1/tools/{executions,approvals}` from hardcoded `== "admin"` to `is_admin_role(...)` for `super_admin` and `org_admin`; added `developer` & `project_manager` roles to `/api/v1/agents/{id}/config` and `/api/v1/models/config`; aligned tool audit `"tool"` lookup in `analyzer.py` and `self_diagnosis.py`; guarded `WebSocket.OPEN` in `useMonitorSocket.ts`; removed unused legacy `WorkspaceIntroCard.tsx` and updated UI phase badges to `"Phase 10 — Final Release"`.
- **Autonomous Self-Diagnosis (`backend/app/autonomy/self_diagnosis.py`)**: Unified health, API telemetry, provider readiness, agent failure rates, workflow incidents, and tool error monitoring with strictly bounded safe remediation (`GET /api/v1/admin/self-diagnosis`, `POST /api/v1/admin/self-diagnosis/remediate`).
- **Final QA & Documentation Suite**: Added `backend/tests/test_phase10_validation_and_qa.py` (20-step E2E journey, 9-agent test, Scenarios A–D, self-diagnosis, 6-task AI quality dataset, 10-point memory test, concurrent load), `frontend/src/__tests__/phase10_ui.test.tsx`, and all 12 Phase 10 final deliverables (`FINAL_PROJECT_REPORT.md`, `SYSTEM_ARCHITECTURE.md`, `AGENT_DOCUMENTATION.md`, `WORKFLOW_DOCUMENTATION.md`, `DATABASE_DOCUMENTATION.md`, `TESTING_REPORT.md`, `SECURITY_AUDIT_REPORT.md`, `DEPLOYMENT_GUIDE.md`, `USER_MANUAL.md`, `KNOWN_LIMITATIONS.md`, updated `API_DOCUMENTATION.md` & `CHANGELOG.md`).

## Phase 9 — Production Readiness, Security Hardening & Cloud Release (`1.0.0`)
- **Security Hardening**: Added JWT `jti` claim generation, session token revocation store, `POST /api/v1/auth/refresh` rotation, and `POST /api/v1/auth/logout` revocation; enforced production `CORS_ORIGINS` non-wildcard check and `APP_SECRET_KEY >= 32` length check; added `SecurityHeadersMiddleware` (CSP, HSTS in prod, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store` on `/api/`) and `MAX_REQUEST_BODY_BYTES` `413` guard.
- **Health Probes & Observability**: Added `/live`, `/ready`, `/health`, `/api/v1/health/live`, and `/api/v1/health/ready` readiness probe (`503` when DB/Redis unavailable); added `APIMetricsCollector` and `GET /api/v1/admin/metrics` integrated with the Admin dashboard.
- **Privacy & Data Governance**: Added `GET /api/v1/users/me/export`, `DELETE /api/v1/users/me`, `DELETE /api/v1/conversations/{conversation_id}`, and UI export/delete controls in `SettingsPage`.
- **Container & CI/CD Hardening**: Hardened `frontend/Dockerfile` (non-root `nginx` on port `8080`), hardened `frontend/nginx.conf`, created `docker-compose.prod.yml`, `.env.production.example`, `.github/workflows/ci.yml`, Phase 9 security/probe/load tests, and the 12-file documentation suite.

## Phase 8 — UX, Personalization & Enterprise SaaS Platform
- Light/Dark/System themes, persistent design tokens, AI Workspace, Projects workspaces & comments, Notifications, Global Search, Analytics Dashboard, Multi-Tenant Organizations, RBAC (`0008_phase8_platform_ux_enterprise.py`).

## Phase 7 — Advanced Reasoning, Autonomous Execution & Self-Improvement
- Structured reasoning engine, task analyzer, decomposition, critic/reflection, failure recovery, gated self-improvement proposals & human approval workflow (`0007_phase7_reasoning_autonomy_improvement.py`).

## Phase 6 — Tool Ecosystem & External Integrations
- Permission-checked Tool Registry & Executor, sandboxed Python execution, SSRF-validated web browser/search, GitHub & MCP adapters (`0006_phase6_tools_and_integrations.py`).

## Phase 5 — Memory & Context Intelligence
- Multi-category memory ingestion, deduplication, retention policies, pgvector + lexical hybrid retrieval, token-budgeted context engine, incremental summarization (`0005_phase5_memory_intelligence.py`).

## Phase 3 & 4 — Nine Specialized Agents & LangGraph Orchestration
- Implemented all 9 independent agents (`manager`, `planner`, `research`, `analysis`, `coding`, `writing`, `verification`, `memory`, `tools`) and stateful LangGraph orchestration with checkpointing and HITL approvals (`0003` & `0004`).

## Phase 1 & 2 — Foundation & Cloud AI Integration
- FastAPI + SQLAlchemy async + PostgreSQL/pgvector + Redis + React/Vite foundation, Argon2id/JWT auth, Google Gemini & Groq provider integrations with fallback routing (`0001` & `0002`).
