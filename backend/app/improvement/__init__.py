"""Phase 7 Controlled Self-Improvement & Change Management exports."""

from app.improvement.analyzer import ExecutionDataAnalyzer
from app.improvement.manager import SelfImprovementManager, self_improvement_manager
from app.improvement.patcher import SafePatchGenerator
from app.improvement.validator import SandboxPatchValidator

__all__ = [
    "ExecutionDataAnalyzer",
    "SafePatchGenerator",
    "SandboxPatchValidator",
    "SelfImprovementManager",
    "self_improvement_manager",
]
