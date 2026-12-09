"""Tests for the unified root launcher (`app.py`) integrating backend and frontend."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient


ROOT_DIR = Path(__file__).resolve().parents[2]


def _load_root_launcher():
    spec = importlib.util.spec_from_file_location("agenthub_root_launcher", ROOT_DIR / "app.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_unified_app_serves_spa_and_api_routes(tmp_path: Path) -> None:
    launcher = _load_root_launcher()

    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<!doctype html><html><body>AgentHub UI</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('agenthub');", encoding="utf-8")

    unified_app = launcher.create_unified_app(dist_dir=dist_dir)

    with TestClient(unified_app) as client:
        root_resp = client.get("/")
        assert root_resp.status_code == 200
        assert "AgentHub UI" in root_resp.text
        assert "script-src 'self'" in root_resp.headers["content-security-policy"]
        assert root_resp.headers["x-frame-options"] == "DENY"

        spa_resp = client.get("/workspace")
        assert spa_resp.status_code == 200
        assert "AgentHub UI" in spa_resp.text

        asset_resp = client.get("/assets/app.js")
        assert asset_resp.status_code == 200
        assert "console.log('agenthub')" in asset_resp.text
        assert "immutable" in asset_resp.headers["cache-control"]

        missing_asset = client.get("/assets/missing.js")
        assert missing_asset.status_code == 404

        traversal_resp = client.get("/../backend/app/main.py")
        assert "FastAPI" not in traversal_resp.text

        health_resp = client.get("/health")
        assert health_resp.status_code == 200

        api_health_resp = client.get("/api/v1/health")
        assert api_health_resp.status_code == 200

        docs_resp = client.get("/docs")
        assert docs_resp.status_code == 200
