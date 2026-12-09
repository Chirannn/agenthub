"""Per-user integration connection manager for OAuth2 and API key credentials."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.core.config import get_settings
from app.tools.exceptions import IntegrationConnectionError
from app.tools.schemas import ConnectIntegrationRequest, IntegrationConnectionInfo
from app.tools.validation import mask_secret


@dataclass
class _StoredCredential:
    integration_name: str
    user_id: str
    auth_type: str
    token: str
    refresh_token: str | None = None
    account_label: str | None = None
    scopes: list[str] = field(default_factory=list)
    expires_at: datetime | None = None
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


_INTEGRATION_CATALOG: dict[str, dict[str, object]] = {
    "web_search": {
        "display_name": "Web Search",
        "category": "web_search",
        "auth_type": "api_key",
        "requires_env_or_user_auth": False,
        "env_attr": "BRAVE_SEARCH_API_KEY",
    },
    "browser": {
        "display_name": "Browser Automation",
        "category": "browser",
        "auth_type": "none",
        "requires_env_or_user_auth": False,
        "env_attr": None,
    },
    "filesystem": {
        "display_name": "Workspace File Storage",
        "category": "filesystem",
        "auth_type": "local_sandbox",
        "requires_env_or_user_auth": False,
        "env_attr": None,
    },
    "documents": {
        "display_name": "Document Processor",
        "category": "documents",
        "auth_type": "local_sandbox",
        "requires_env_or_user_auth": False,
        "env_attr": None,
    },
    "code": {
        "display_name": "Sandboxed Python Runtime",
        "category": "code",
        "auth_type": "local_sandbox",
        "requires_env_or_user_auth": False,
        "env_attr": None,
    },
    "github": {
        "display_name": "GitHub",
        "category": "developer",
        "auth_type": "oauth2",
        "requires_env_or_user_auth": True,
        "env_attr": "GITHUB_TOKEN",
    },
    "productivity": {
        "display_name": "Productivity & Calendar/Mail",
        "category": "productivity",
        "auth_type": "oauth2",
        "requires_env_or_user_auth": False,
        "env_attr": None,
    },
    "mcp": {
        "display_name": "MCP Server Gateway",
        "category": "mcp",
        "auth_type": "api_key",
        "requires_env_or_user_auth": False,
        "env_attr": None,
    },
}


class IntegrationConnectionManager:
    """Manages OAuth2/API-key connection states without leaking raw credentials."""

    def __init__(self) -> None:
        self._credentials: dict[tuple[str, str], _StoredCredential] = {}

    def _ensure_known(self, integration_name: str) -> dict[str, object]:
        meta = _INTEGRATION_CATALOG.get(integration_name)
        if meta is None:
            raise IntegrationConnectionError(
                integration_name,
                f"Unknown integration '{integration_name}'.",
            )
        return meta

    def connect(
        self,
        integration_name: str,
        *,
        user_id: str,
        request: ConnectIntegrationRequest,
    ) -> IntegrationConnectionInfo:
        self._ensure_known(integration_name)
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=request.expires_in_seconds)
            if request.expires_in_seconds
            else None
        )
        cred = _StoredCredential(
            integration_name=integration_name,
            user_id=user_id,
            auth_type=request.auth_type,
            token=request.token.strip(),
            refresh_token=request.refresh_token.strip() if request.refresh_token else None,
            account_label=request.account_label,
            scopes=list(request.scopes),
            expires_at=expires_at,
        )
        self._credentials[(user_id, integration_name)] = cred
        return self.get_status(integration_name, user_id=user_id)

    def disconnect(self, integration_name: str, *, user_id: str) -> IntegrationConnectionInfo:
        self._ensure_known(integration_name)
        self._credentials.pop((user_id, integration_name), None)
        return self.get_status(integration_name, user_id=user_id)

    def get_token(self, integration_name: str, *, user_id: str | None) -> str | None:
        """Return valid user token or environment credential strictly for backend tool execution."""
        meta = self._ensure_known(integration_name)
        if user_id:
            cred = self._credentials.get((user_id, integration_name))
            if cred is not None:
                if cred.expires_at and cred.expires_at <= datetime.now(timezone.utc):
                    raise IntegrationConnectionError(
                        integration_name,
                        f"Credentials for '{integration_name}' have expired. Please reconnect.",
                    )
                return cred.token

        env_attr = meta.get("env_attr")
        if isinstance(env_attr, str) and env_attr:
            val = getattr(get_settings(), env_attr, "")
            if isinstance(val, str) and val.strip():
                return val.strip()
        return None

    def is_connected(self, integration_name: str, *, user_id: str | None) -> bool:
        meta = self._ensure_known(integration_name)
        if not meta["requires_env_or_user_auth"]:
            return True
        try:
            return bool(self.get_token(integration_name, user_id=user_id))
        except IntegrationConnectionError:
            return False

    def get_status(self, integration_name: str, *, user_id: str | None) -> IntegrationConnectionInfo:
        meta = self._ensure_known(integration_name)
        cred = self._credentials.get((user_id, integration_name)) if user_id else None
        env_attr = meta.get("env_attr")
        env_val = getattr(get_settings(), env_attr, "") if isinstance(env_attr, str) and env_attr else ""

        if cred is not None:
            expired = bool(cred.expires_at and cred.expires_at <= datetime.now(timezone.utc))
            return IntegrationConnectionInfo(
                integration_name=integration_name,
                display_name=str(meta["display_name"]),
                category=str(meta["category"]),
                auth_type=str(cred.auth_type),  # type: ignore[arg-type]
                connected=not expired,
                status="expired" if expired else "connected",
                account_label=cred.account_label,
                scopes=list(cred.scopes),
                token_hint=mask_secret(cred.token),
                expires_at=cred.expires_at.isoformat() if cred.expires_at else None,
                updated_at=cred.updated_at.isoformat(),
                requires_env_or_user_auth=bool(meta["requires_env_or_user_auth"]),
            )

        if isinstance(env_val, str) and env_val.strip():
            return IntegrationConnectionInfo(
                integration_name=integration_name,
                display_name=str(meta["display_name"]),
                category=str(meta["category"]),
                auth_type=str(meta["auth_type"]),  # type: ignore[arg-type]
                connected=True,
                status="configured_env",
                account_label="Environment Config",
                token_hint=mask_secret(env_val),
                requires_env_or_user_auth=bool(meta["requires_env_or_user_auth"]),
            )

        if not meta["requires_env_or_user_auth"]:
            return IntegrationConnectionInfo(
                integration_name=integration_name,
                display_name=str(meta["display_name"]),
                category=str(meta["category"]),
                auth_type=str(meta["auth_type"]),  # type: ignore[arg-type]
                connected=True,
                status="connected",
                account_label="Built-in Ready",
                requires_env_or_user_auth=False,
            )

        return IntegrationConnectionInfo(
            integration_name=integration_name,
            display_name=str(meta["display_name"]),
            category=str(meta["category"]),
            auth_type=str(meta["auth_type"]),  # type: ignore[arg-type]
            connected=False,
            status="disconnected",
            requires_env_or_user_auth=True,
        )

    def list_statuses(self, *, user_id: str | None) -> list[IntegrationConnectionInfo]:
        return [self.get_status(name, user_id=user_id) for name in _INTEGRATION_CATALOG]
