"""Input and structured output schemas for the Writing Agent."""

from typing import Literal

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class WritingInput(AgentInputBase):
    """Validated input payload for the Writing Agent."""

    document_type: Literal[
        "technical_documentation",
        "research_report",
        "summary",
        "project_documentation",
        "outline",
        "article",
        "formal_report",
    ] = "technical_documentation"
    tone: str = Field(default="professional", max_length=40)
    output_format: Literal["markdown", "json"] = "markdown"
    generate_downloadable_artifact: bool = False


class WritingOutput(BaseModel):
    """Structured content output produced by the Writing Agent."""

    title: str
    document_type: str
    tone: str
    sections: list[dict[str, str]] = Field(default_factory=list)
    full_content: str
    unsupported_claim_notes: list[str] = Field(default_factory=list)
    artifact: dict | None = None
