"""Intelligent Task Analyzer classifying objectives, constraints, risks, and ambiguities."""

import re
from typing import Any

from app.reasoning.schemas import ComplexityLevel, RiskLevel, TaskAnalysisResult, TaskCategory

_CATEGORY_LEGACY_MAP: dict[TaskCategory, str] = {
    "information_retrieval": "research",
    "research": "research",
    "data_analysis": "analysis",
    "coding": "coding",
    "debugging": "coding",
    "document_generation": "writing",
    "project_development": "multi_agent_workflow",
    "planning": "planning",
    "problem_solving": "analysis",
    "multi_step_workflows": "multi_agent_workflow",
    "external_tool_operations": "tooling",
}

_CATEGORY_KEYWORDS: list[tuple[TaskCategory, tuple[str, ...]]] = [
    ("debugging", ("debug", "bug", "traceback", "exception", "stack trace", "fix error", "failing test", "crash")),
    ("external_tool_operations", ("github", "mcp", "browser", "web search", "filesystem", "workspace file", "tool", "api call")),
    ("project_development", ("full project", "architecture", "end-to-end", "build app", "microservice", "platform", "system design")),
    ("multi_step_workflows", ("and then", "after that", "workflow", "pipeline", "multi-step", "step by step")),
    ("data_analysis", ("analyze data", "dataset", "statistics", "metrics", "csv", "variance", "correlation", "swot", "compare")),
    ("coding", ("code", "python", "typescript", "function", "script", "implement", "refactor", "endpoint", "algorithm")),
    ("document_generation", ("write", "draft", "report", "document", "markdown", "proposal", "summary", "pdf", "docx")),
    ("planning", ("plan", "roadmap", "milestone", "decompose", "schedule", "strategy")),
    ("research", ("research", "investigate", "literature", "deep dive", "sources", "survey")),
    ("information_retrieval", ("find", "lookup", "what is", "who is", "list", "fetch", "search")),
]

_AMBIGUOUS_PATTERNS = (
    re.compile(r"^\s*(fix it|do it|help|make it better|handle this|run that|update it)\s*[.!?]*\s*$", re.I),
    re.compile(r"^\s*(the thing|that file|this bug|some data)\s*[.!?]*\s*$", re.I),
)

_HIGH_RISK_KEYWORDS = ("delete", "drop ", "truncate", "production", "deploy", "rollback", "secret", "credential", "payment")
_MEDIUM_RISK_KEYWORDS = ("overwrite", "write file", "execute", "sandbox", "external api", "modify", "github", "push")


class TaskAnalyzer:
    """Deterministically analyzes user requests without leaking private chain-of-thought."""

    def analyze(
        self,
        prompt: str,
        *,
        constraints: list[str] | None = None,
        permissions: dict[str, Any] | None = None,
        memory_context: list[dict[str, Any]] | None = None,
    ) -> TaskAnalysisResult:
        cleaned = " ".join(prompt.strip().split())
        lower = cleaned.lower()
        perms = permissions or {}
        constraint_list = list(constraints or [])

        category = self._classify_category(lower)
        legacy_cat = _CATEGORY_LEGACY_MAP[category]
        complexity = self._estimate_complexity(cleaned, lower, category)
        risk_level = self._assess_risk(lower)
        missing_info, questions = self._detect_missing_info(cleaned, lower, category)
        required_caps = self._infer_capabilities(category, lower)
        required_perms = self._infer_permissions(category, lower, risk_level)
        deps = self._infer_dependencies(category, lower)
        completion_criteria = self._derive_completion_criteria(cleaned, category)
        expected_output = self._infer_expected_output(category)

        assumptions: list[str] = []
        decisions = [
            f"Classified request as '{category}' ({complexity} complexity, {risk_level} risk).",
            f"Selected capabilities: {', '.join(required_caps)}.",
        ]
        if memory_context:
            decisions.append(f"Retrieved {len(memory_context)} relevant memory item(s) for context grounding.")
        if not missing_info:
            assumptions.append("Proceeding with explicit user instructions and repository defaults.")

        # Compute calibrated initial understanding confidence
        clarity_bonus = 0.0 if missing_info else 0.20
        detail_bonus = min(0.15, len(cleaned) / 600.0)
        confidence = round(min(0.95, 0.55 + clarity_bonus + detail_bonus), 3)

        return TaskAnalysisResult(
            objective=cleaned[:300] if cleaned else "Clarify user objective",
            problem_statement=cleaned,
            task_category=category,
            legacy_category=legacy_cat,
            complexity=complexity,
            expected_output=expected_output,
            required_capabilities=required_caps,
            constraints=constraint_list,
            dependencies=deps,
            risk_level=risk_level,
            required_permissions=required_perms,
            completion_criteria=completion_criteria,
            missing_information=missing_info,
            clarification_questions=questions,
            assumptions=assumptions,
            decisions=decisions,
            ready_for_execution=len(missing_info) == 0,
            confidence_score=confidence,
        )

    @staticmethod
    def _classify_category(lower: str) -> TaskCategory:
        matches: list[TaskCategory] = []
        for cat, keywords in _CATEGORY_KEYWORDS:
            if any(kw in lower for kw in keywords):
                matches.append(cat)
        if not matches:
            return "problem_solving"
        # Multiple distinct domain keywords signal multi-step workflow unless project/debug already matched
        if len(matches) >= 3 and matches[0] not in ("project_development", "debugging"):
            return "multi_step_workflows"
        return matches[0]

    @staticmethod
    def _estimate_complexity(cleaned: str, lower: str, category: TaskCategory) -> ComplexityLevel:
        word_count = len(cleaned.split())
        multi_clause = sum(1 for sep in (" and ", " then ", ";", "\n", " with ", " including ") if sep in lower)
        if category in ("project_development", "multi_step_workflows") or word_count >= 45 or multi_clause >= 3:
            return "high"
        if word_count <= 14 and multi_clause == 0 and category in (
            "information_retrieval",
            "problem_solving",
            "planning",
        ):
            return "low"
        if word_count <= 10 and category in ("coding", "data_analysis", "document_generation"):
            return "low"
        return "medium"

    @staticmethod
    def _assess_risk(lower: str) -> RiskLevel:
        if any(kw in lower for kw in _HIGH_RISK_KEYWORDS):
            return "high"
        if any(kw in lower for kw in _MEDIUM_RISK_KEYWORDS):
            return "medium"
        return "low"

    @staticmethod
    def _detect_missing_info(cleaned: str, lower: str, category: TaskCategory) -> tuple[list[str], list[str]]:
        missing: list[str] = []
        questions: list[str] = []

        if len(cleaned) < 6 or any(pat.match(cleaned) for pat in _AMBIGUOUS_PATTERNS):
            missing.append("Specific target, scope, or problem description is missing.")
            questions.append("What specific system, file, or question would you like AgentHub to work on?")
            return missing, questions

        # Only ask when essential context is genuinely absent
        if category == "debugging" and len(cleaned.split()) < 6 and "error" not in lower and "test" not in lower:
            missing.append("Error message, symptom, or failing component is unspecified.")
            questions.append("Which component or error message should be debugged?")
        elif category == "external_tool_operations" and ("github" in lower and "/" not in cleaned and "repo" not in lower):
            # Allow generic inquiries ("list github capabilities") without nagging
            if any(verb in lower for verb in ("create issue", "open pr", "fetch repo", "commit")):
                missing.append("Target repository owner/name is required for GitHub write/fetch operation.")
                questions.append("Which GitHub repository (owner/repo) should be targeted?")

        return missing, questions

    @staticmethod
    def _infer_capabilities(category: TaskCategory, lower: str) -> list[str]:
        base = {
            "information_retrieval": ["web_search", "fact_verification"],
            "research": ["web_search", "source_synthesis", "fact_verification"],
            "data_analysis": ["statistical_reasoning", "tradeoff_comparison"],
            "coding": ["code_generation", "sandbox_testing"],
            "debugging": ["root_cause_analysis", "code_generation", "test_verification"],
            "document_generation": ["technical_writing", "quality_verification"],
            "project_development": ["task_decomposition", "research", "code_generation", "verification"],
            "planning": ["task_decomposition", "dependency_mapping"],
            "problem_solving": ["structured_analysis", "verification"],
            "multi_step_workflows": ["task_decomposition", "multi_agent_coordination", "verification"],
            "external_tool_operations": ["tool_discovery", "schema_validation", "permission_enforcement"],
        }.get(category, ["structured_analysis"])

        caps = list(base)
        if any(k in lower for k in ("memory", "previous", "earlier", "remember")) and "memory_retrieval" not in caps:
            caps.append("memory_retrieval")
        return caps

    @staticmethod
    def _infer_permissions(category: TaskCategory, lower: str, risk: RiskLevel) -> list[str]:
        perms: list[str] = ["allow_memory_read"]
        if category in ("information_retrieval", "research") or "search" in lower or "web" in lower:
            perms.append("allow_web_search")
        if category in ("coding", "debugging", "project_development") and any(
            k in lower for k in ("run", "execute", "test", "sandbox")
        ):
            perms.append("allow_sandbox_exec")
        if category == "external_tool_operations" or risk == "high":
            perms.append("allow_external_tools")
        if "remember" in lower or "save to memory" in lower:
            perms.append("allow_memory_write")
        return perms

    @staticmethod
    def _infer_dependencies(category: TaskCategory, lower: str) -> list[str]:
        deps: list[str] = []
        if category in ("research", "information_retrieval"):
            deps.append("Configured web search or verified source availability")
        if category == "external_tool_operations":
            deps.append("Registered tool availability and user authorization")
        if "database" in lower or "postgres" in lower:
            deps.append("Database connectivity")
        return deps

    @staticmethod
    def _derive_completion_criteria(cleaned: str, category: TaskCategory) -> list[str]:
        criteria = [f"Address core objective: {cleaned[:140]}"]
        if category in ("coding", "debugging"):
            criteria.append("Provide validated code or root-cause fix without unverified execution claims.")
        elif category in ("research", "information_retrieval"):
            criteria.append("Cite only verified sources and summarize evidence gaps honestly.")
        elif category == "document_generation":
            criteria.append("Deliver a structured, complete document covering all requested sections.")
        else:
            criteria.append("Verify consistency, completeness, and adherence to user constraints.")
        return criteria

    @staticmethod
    def _infer_expected_output(category: TaskCategory) -> str:
        return {
            "information_retrieval": "Concise, source-backed answer",
            "research": "Structured research findings with verified references",
            "data_analysis": "Quantitative/comparative analysis with key insights",
            "coding": "Implemented code and test/validation summary",
            "debugging": "Root-cause diagnosis, targeted fix, and verification result",
            "document_generation": "Formatted deliverable document",
            "project_development": "Architecture plan, implementation steps, and verification report",
            "planning": "Dependency-aware execution roadmap with milestones",
            "problem_solving": "Clear recommendation supported by reasoning and trade-offs",
            "multi_step_workflows": "Synthesized multi-agent deliverable passing verification",
            "external_tool_operations": "Audited tool execution output with status summary",
        }.get(category, "Validated response")
