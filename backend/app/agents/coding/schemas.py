"""Input and structured output schemas for the Coding Agent."""

from typing import Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class CodingInput(AgentInputBase):
    """Validated input payload for the Coding Agent."""

    task_mode: Literal[
        "generate",
        "explain",
        "review",
        "fix",
        "test_generation",
        "error_analysis",
    ] = "generate"
    language: str = Field(default="python", min_length=1, max_length=40)
    existing_code: str | None = Field(default=None, max_length=100000)
    error_trace: str | None = Field(default=None, max_length=32000)
    run_in_sandbox: bool = False


class CodingOutput(BaseModel):
    """Structured coding output including explicit sandbox verification flags."""

    language: str
    task_mode: str
    explanation: str
    code: str = ""
    tests_code: str = ""
    issues_found: list[str] = Field(default_factory=list)
    verified_execution: bool = False
    sandbox_report: dict | None = None
