"""Single-command local launcher for AgentHub (integrated Backend + Frontend).

Usage:
    py app.py
    py app.py --port 8080 --open
    py app.py --rebuild
"""

from __future__ import annotations

import argparse
import asyncio
import mimetypes
import os
import secrets
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any, Callable, Awaitable

ROOT_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT_DIR / "backend"
FRONTEND_DIR = ROOT_DIR / "frontend"
FRONTEND_DIST_DIR = FRONTEND_DIR / "dist"

BACKEND_PASS_THROUGH_EXACT = {
    "/docs",
    "/docs/oauth2-redirect",
    "/redoc",
    "/openapi.json",
    "/health",
    "/live",
    "/ready",
}

UI_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' ws: wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'"
)


def _find_venv_python() -> Path | None:
    """Return the backend virtualenv Python executable if present."""
    candidates = [
        BACKEND_DIR / "venv" / "Scripts" / "python.exe",
        BACKEND_DIR / "venv" / "bin" / "python",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _ensure_venv_python() -> None:
    """Re-launch inside backend/venv Python when invoked with global `py app.py`."""
    if os.environ.get("_AGENTHUB_IN_VENV") == "1":
        return

    venv_python = _find_venv_python()
    if venv_python is None:
        return

    try:
        current_exe = Path(sys.executable).resolve()
        target_exe = venv_python.resolve()
    except OSError:
        current_exe = Path(sys.executable)
        target_exe = venv_python

    if current_exe == target_exe or str(venv_python.parent) in str(current_exe.parent):
        return

    env = os.environ.copy()
    env["_AGENTHUB_IN_VENV"] = "1"
    result = subprocess.run(
        [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]],
        env=env,
        cwd=str(ROOT_DIR),
    )
    raise SystemExit(result.returncode)


def _find_npm_executable() -> str | None:
    """Locate npm safely on Windows (`npm.cmd` avoids PowerShell .ps1 policy errors)."""
    if os.name == "nt":
        return shutil.which("npm.cmd") or shutil.which("npm")
    return shutil.which("npm")


def _frontend_needs_build(force_rebuild: bool = False) -> bool:
    """Return True when `frontend/dist/index.html` is missing or older than source files."""
    if force_rebuild:
        return True

    dist_index = FRONTEND_DIST_DIR / "index.html"
    if not dist_index.is_file():
        return True

    dist_mtime = dist_index.stat().st_mtime
    watch_paths = [
        FRONTEND_DIR / "index.html",
        FRONTEND_DIR / "package.json",
        FRONTEND_DIR / "vite.config.ts",
    ]
    for path in watch_paths:
        if path.is_file() and path.stat().st_mtime > dist_mtime:
            return True

    src_dir = FRONTEND_DIR / "src"
    if src_dir.is_dir():
        for file_path in src_dir.rglob("*"):
            if file_path.is_file() and file_path.stat().st_mtime > dist_mtime:
                return True

    return False


def ensure_frontend_built(force_rebuild: bool = False) -> None:
    """Build `frontend/dist` configured for same-origin `/api/v1` access when needed."""
    if not _frontend_needs_build(force_rebuild=force_rebuild):
        return

    npm_bin = _find_npm_executable()
    if not npm_bin:
        if (FRONTEND_DIST_DIR / "index.html").is_file():
            print("[AgentHub] npm not found on PATH; serving existing frontend/dist build.")
            return
        raise RuntimeError(
            "npm was not found on PATH and frontend/dist/index.html does not exist. "
            "Install Node.js or build the frontend manually."
        )

    node_modules = FRONTEND_DIR / "node_modules"
    env = os.environ.copy()
    env["VITE_API_BASE_URL"] = "/api/v1"
    env["VITE_WS_BASE_URL"] = "/api/v1"

    if not node_modules.is_dir():
        print("[AgentHub] Installing frontend dependencies (`npm install`)...")
        subprocess.run([npm_bin, "install"], cwd=str(FRONTEND_DIR), env=env, check=True)

    print("[AgentHub] Building frontend bundle (`npm run build`)...")
    subprocess.run([npm_bin, "run", "build"], cwd=str(FRONTEND_DIR), env=env, check=True)


def _dotenv_has_placeholder_secret() -> bool:
    """Detect if a local `.env` defines an example `replace-with` APP_SECRET_KEY."""
    for env_path in (ROOT_DIR / ".env", BACKEND_DIR / ".env"):
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key.strip() == "APP_SECRET_KEY" and "replace-with" in value.lower():
                    return True
        except OSError:
            continue
    return False


def _configure_local_runtime_env(host: str, port: int) -> None:
    """Ensure local launch environment variables are safe before importing backend settings."""
    display_host = "localhost" if host in {"127.0.0.1", "0.0.0.0", "::"} else host
    base_origin = f"http://{display_host}:{port}"
    local_origins = [
        base_origin,
        f"http://localhost:{port}",
        f"http://127.0.0.1:{port}",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]
    deduped_origins = ",".join(dict.fromkeys(local_origins))

    os.environ.setdefault("FRONTEND_URL", base_origin)
    os.environ.setdefault("BACKEND_URL", base_origin)
    os.environ.setdefault("CORS_ORIGINS", deduped_origins)

    current_secret = os.environ.get("APP_SECRET_KEY", "")
    if (not current_secret and _dotenv_has_placeholder_secret()) or "replace-with" in current_secret.lower():
        os.environ["APP_SECRET_KEY"] = secrets.token_urlsafe(32)


def _is_backend_path(path: str) -> bool:
    """Return True if request path belongs to the FastAPI backend rather than SPA assets."""
    return path == "/api" or path.startswith("/api/") or path in BACKEND_PASS_THROUGH_EXACT


def _resolve_static_file(dist_dir: Path, request_path: str) -> tuple[Path | None, bool]:
    """Resolve a safe file inside `dist_dir`.

    Returns `(file_path, is_missing_asset)`.
    """
    resolved_dist = dist_dir.resolve()
    clean_rel = request_path.lstrip("/")
    if clean_rel:
        candidate = (resolved_dist / clean_rel).resolve()
        if candidate.is_relative_to(resolved_dist) and candidate.is_file():
            return candidate, False
        if request_path.startswith("/assets/"):
            return None, True

    index_file = resolved_dist / "index.html"
    if index_file.is_file():
        return index_file, False
    return None, True


def create_unified_app(dist_dir: Path = FRONTEND_DIST_DIR) -> Callable[[dict[str, Any], Any, Any], Awaitable[None]]:
    """Create a single ASGI app integrating the FastAPI backend and built React SPA."""
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    from app.main import app as backend_app  # type: ignore[import-not-found]
    from starlette.responses import FileResponse, JSONResponse

    resolved_dist = dist_dir.resolve()

    async def unified_asgi_app(scope: dict[str, Any], receive: Any, send: Any) -> None:
        scope_type = scope.get("type")

        if scope_type in {"lifespan", "websocket"}:
            await backend_app(scope, receive, send)
            return

        if scope_type != "http":
            await backend_app(scope, receive, send)
            return

        path = scope.get("path", "/")
        if _is_backend_path(path):
            await backend_app(scope, receive, send)
            return

        file_path, is_missing_asset = _resolve_static_file(resolved_dist, path)
        if file_path is None:
            response = JSONResponse(
                status_code=404,
                content={
                    "detail": (
                        "Frontend asset not found."
                        if is_missing_asset
                        else "Frontend build missing. Run `py app.py --rebuild`."
                    )
                },
            )
            await response(scope, receive, send)
            return

        media_type, _ = mimetypes.guess_type(str(file_path))
        headers = {
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "strict-origin-when-cross-origin",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
            "Content-Security-Policy": UI_CONTENT_SECURITY_POLICY,
            "Cache-Control": (
                "public, max-age=31536000, immutable"
                if path.startswith("/assets/")
                else "no-cache"
            ),
        }
        response = FileResponse(
            path=str(file_path),
            media_type=media_type or "application/octet-stream",
            headers=headers,
        )
        await response(scope, receive, send)

    return unified_asgi_app


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run AgentHub (Backend + Frontend) on localhost.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    parser.add_argument("--rebuild", action="store_true", help="Force rebuild of frontend/dist")
    parser.add_argument("--skip-build", action="store_true", help="Skip automatic frontend build check")
    parser.add_argument("--open", action="store_true", help="Open the app in your default browser")
    return parser.parse_args()


def main() -> None:
    _ensure_venv_python()
    args = _parse_args()

    if not args.skip_build:
        ensure_frontend_built(force_rebuild=args.rebuild)

    _configure_local_runtime_env(host=args.host, port=args.port)

    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))

    import uvicorn

    unified_app = create_unified_app()
    url_host = "localhost" if args.host in {"127.0.0.1", "0.0.0.0", "::"} else args.host
    app_url = f"http://{url_host}:{args.port}"

    print("")
    print("============================================================")
    print(" AgentHub — Unified Local Server (Backend + Frontend)")
    print(f" Web App   : {app_url}")
    print(f" API Docs  : {app_url}/docs")
    print(f" Health    : {app_url}/health")
    print(" Press CTRL+C to stop")
    print("============================================================")
    print("")

    if args.open:
        webbrowser.open(app_url)

    config = uvicorn.Config(
        unified_app,
        host=args.host,
        port=args.port,
        log_level=os.environ.get("LOG_LEVEL", "info").lower(),
    )
    server = uvicorn.Server(config)
    if sys.platform == "win32":
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)
    else:
        server.run()


if __name__ == "__main__":
    main()
