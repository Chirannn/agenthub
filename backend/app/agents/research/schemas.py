"""Input and structured citation output schemas for the Research Agent."""

from pydantic import BaseModel, Field

from app.agents.base.schemas import AgentInputBase


class ResearchInput(AgentInputBase):
    """Validated input payload for the Research Agent."""

    use_web_search: bool = True
    max_results: int = Field(default=5, ge=1, le=10)
    provided_sources: list[dict[str, str]] = Field(default_factory=list)


class ResearchCitation(BaseModel):
    """Verified source citation returned by Research Agent."""

    title: str
    url: str
    snippet: str
    relevance_score: float = Field(ge=0.0, le=1.0)


class ResearchOutput(BaseModel):
    """Structured research output distinguishing verified facts from uncertainties."""

    query: str
    summary: str
    verified_findings: list[str] = Field(default_factory=list)
    assumptions_or_gaps: list[str] = Field(default_factory=list)
    citations: list[ResearchCitation] = Field(default_factory=list)
    uncertainty_level: str = "medium"
