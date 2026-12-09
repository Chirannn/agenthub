"""Enterprise Role-Based Access Control (RBAC) helpers."""

from typing import Literal

EnterpriseRole = Literal[
    "super_admin",
    "org_admin",
    "project_manager",
    "developer",
    "standard_user",
]

VALID_ROLES: set[str] = {
    "super_admin",
    "org_admin",
    "project_manager",
    "developer",
    "standard_user",
    "admin",
    "member",
}

ROLE_RANK: dict[str, int] = {
    "standard_user": 1,
    "member": 1,
    "developer": 2,
    "project_manager": 3,
    "org_admin": 4,
    "admin": 5,
    "super_admin": 5,
}


def normalize_role(role: str | None) -> str:
    if not role:
        return "unknown"
    r = role.strip().lower()
    if r == "admin":
        return "super_admin"
    if r == "member":
        return "standard_user"
    return r


def is_admin_role(role: str | None) -> bool:
    return normalize_role(role) in ("super_admin", "org_admin")


def is_super_admin_role(role: str | None) -> bool:
    return normalize_role(role) == "super_admin"
