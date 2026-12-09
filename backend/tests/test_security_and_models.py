"""Tests for security utilities, configuration validation, and ORM model registry."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.database.base import Base
import app.models  # noqa: F401


def test_password_hashing_and_verification():
    hashed = hash_password("StrongPassword123!")
    assert hashed != "StrongPassword123!"
    assert verify_password("StrongPassword123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_jwt_access_and_refresh_tokens():
    access = create_access_token("user-123", role="admin")
    decoded = decode_token(access, expected_type="access")
    assert decoded["sub"] == "user-123"
    assert decoded["role"] == "admin"

    refresh = create_refresh_token("user-123")
    with pytest.raises(AuthenticationError):
        decode_token(refresh, expected_type="access")


def test_config_rejects_placeholder_secret():
    with pytest.raises(ValidationError):
        Settings(APP_SECRET_KEY="replace-with-cryptographically-random-secret-key")


def test_all_16_database_entities_registered():
    expected_tables = {
        "users",
        "conversations",
        "messages",
        "agents",
        "agent_configs",
        "tasks",
        "subtasks",
        "execution_records",
        "agent_communication_logs",
        "memory_records",
        "model_providers",
        "model_configs",
        "tool_registry",
        "tool_execution_records",
        "usage_statistics",
        "audit_logs",
        "reasoning_sessions",
        "execution_strategies",
        "task_evaluations",
        "agent_performance",
        "failure_incidents",
        "recovery_attempts",
        "improvement_proposals",
        "proposed_code_changes",
        "change_validations",
        "change_approvals",
        "autonomy_configurations",
        "user_preferences",
        "organizations",
        "organization_members",
        "projects",
        "project_members",
        "notifications",
        "user_activities",
        "user_sessions",
        "shared_resources",
        "project_comments",
        "autonomous_learning_signals",
        "agent_optimization_experiments",
        "autonomous_security_incidents",
        "autonomous_resource_recommendations",
    }
    actual_tables = set(Base.metadata.tables.keys())
    assert expected_tables.issubset(actual_tables)
    assert len(actual_tables) == 41
