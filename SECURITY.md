# AgentHub Security Architecture & Hardening Guide

## 1. Authentication & Token Lifecycle

- **Password Hashing**: Argon2id via `pwdlib.PasswordHash.recommended()` (`backend/app/core/security.py`).
- **JWT Signing**: Signed with `HS256` (configurable `JWT_ALGORITHM`) using `APP_SECRET_KEY`. Every token carries `"sub"`, `"type"` (`access` or `refresh`), `"jti"` (unique UUID hex), `"iat"`, and `"exp"`.
- **Token Refresh & Rotation**: `POST /api/v1/auth/refresh` validates the refresh token, revokes the consumed refresh token `jti`, and issues a fresh access/refresh pair.
- **Logout & Revocation**: `POST /api/v1/auth/logout` revokes both the active bearer access token and optional refresh token `jti` (`revoke_token`), causing subsequent requests with revoked tokens to fail with `401`.
- **Token Storage (Frontend)**: Access tokens are stored in `window.sessionStorage` (never `localStorage`), cleared on sign-out or account deletion.

---

## 2. Authorization, Multi-Tenancy & Data Isolation

- **Role Normalization & Strict RBAC**: `app/platform/rbac.py` normalizes enterprise roles (`super_admin`, `org_admin`, `project_manager`, `developer`, `standard_user`) and legacy `admin`/`member` aliases without silently upgrading unrecognized roles (e.g., `"viewer"`).
- **Protected Administrative Endpoints**: `/api/v1/admin/*` routes strictly require `admin`, `super_admin`, or `org_admin`. Role promotion requires `admin` or `super_admin`.
- **Resource Ownership Checks**:
  - Conversations (`GET/PATCH/DELETE /api/v1/conversations/{id}`), memory records (`app/memory/privacy.py`), projects (`app/platform/projects.py`), and notifications (`app/platform/notifications.py`) verify caller `user_id` ownership or explicit membership before returning or mutating data.
  - Cross-tenant / cross-user access returns `403 Forbidden`.

---

## 3. HTTP, CORS & Transport Hardening

- **Production Startup Validation** (`backend/app/core/config.py`):
  - Rejects `dev-only-` prefix keys and unreplaced placeholders.
  - Requires `APP_SECRET_KEY` length `>= 32` in `production`.
  - Requires `APP_DEBUG=false` in `production`.
  - Rejects wildcard `*` in `CORS_ORIGINS` when `APP_ENV=production`.
- **Security Headers (`SecurityHeadersMiddleware` & `frontend/nginx.conf`)**:
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`
  - `Content-Security-Policy` restricting script/frame ancestors
  - `Cache-Control: no-store` & `Pragma: no-cache` on `/api/*`
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains` when `APP_ENV=production`
- **Payload & Rate Limits**:
  - `SecurityHeadersMiddleware` rejects requests whose `Content-Length` exceeds `MAX_REQUEST_BODY_BYTES` (default 10 MB) with `413`.
  - `nginx.conf` enforces `client_max_body_size 10m` and `server_tokens off`.
  - `RateLimitMiddleware` enforces per-client window limits via Redis with local fallback (health/liveness probes exempted).

---

## 4. AI, Tool, Memory & Sandbox Safety

- **Untrusted Context Isolation**: Prompt/memory/external tool strings are sanitized via `sanitize_untrusted_text` and wrapped in `### UNTRUSTED CONTEXT ###` boundaries so retrieved text cannot override system instructions.
- **Secret Protection**: `redact_secrets` masks API keys/tokens in tool outputs, memory ingestion blocks secret storage (`enforce_no_secrets`), and error handlers omit stack traces in production.
- **SSRF & Filesystem Protections**: `validate_safe_external_url` blocks loopback, RFC1918 private networks, link-local metadata endpoints (`169.254.169.254`), and non-HTTP schemes; `FileSystemTool` and `SafePatchGenerator` enforce path canonicalization inside configured workspace boundaries.
- **Sandboxed Code Execution**: `sandbox_service.py` executes Python inside an isolated subprocess with stripped environment variables, blocked socket/process syscalls, timeouts, and memory/output caps.
- **Human-in-the-Loop & Controlled Autonomy**: Risky tool actions and self-improvement code patches require explicit human approval (`change_approvals`); agents cannot escalate their own autonomy level (`AutonomyManager`) or deploy unreviewed code.

---

## 5. Privacy & Data Governance

- **Data Portability**: `GET /api/v1/users/me/export` returns the user's profile (excluding `hashed_password`), preferences, conversations, sanitized memories (excluding raw vector floats), projects, and notifications, and records an audit event.
- **Right to Erasure**: `DELETE /api/v1/conversations/{conversation_id}` deletes individual conversations; `DELETE /api/v1/users/me` clears owned runtime conversations, memories, preferences, notifications, deletes/deactivates the user record, revokes the active JWT, and records an audit log entry.
