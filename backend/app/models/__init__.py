"""SQLAlchemy ORM model registry exporting all AgentHub entities."""

from app.models.agent import Agent, AgentConfig
from app.models.conversation import Conversation, Message
from app.models.memory import MemoryRecord
from app.models.model_registry import ModelConfig, ModelProvider
from app.models.observability import AuditLog, UsageStatistic
from app.models.phase7 import (
    AgentPerformance,
    AutonomyConfiguration,
    ChangeApproval,
    ChangeValidation,
    ExecutionStrategy,
    FailureIncident,
    ImprovementProposal,
    ProposedCodeChange,
    ReasoningSession,
    RecoveryAttempt,
    TaskEvaluation,
)
from app.models.phase8 import (
    Notification,
    Organization,
    OrganizationMember,
    Project,
    ProjectComment,
    ProjectMember,
    SharedResource,
    UserActivity,
    UserPreference,
    UserSession,
)
from app.models.phase11 import (
    LearningSignal,
    OptimizationExperiment,
    ResourceRecommendation,
    SecurityIncident,
)
from app.models.task import AgentCommunicationLog, ExecutionRecord, Subtask, Task
from app.models.tool import ToolExecutionRecord, ToolRegistry
from app.models.user import User

__all__ = [
    "User",
    "Conversation",
    "Message",
    "Agent",
    "AgentConfig",
    "Task",
    "Subtask",
    "ExecutionRecord",
    "AgentCommunicationLog",
    "MemoryRecord",
    "ModelProvider",
    "ModelConfig",
    "ToolRegistry",
    "ToolExecutionRecord",
    "UsageStatistic",
    "AuditLog",
    "ReasoningSession",
    "ExecutionStrategy",
    "TaskEvaluation",
    "AgentPerformance",
    "FailureIncident",
    "RecoveryAttempt",
    "ImprovementProposal",
    "ProposedCodeChange",
    "ChangeValidation",
    "ChangeApproval",
    "AutonomyConfiguration",
    "UserPreference",
    "Organization",
    "OrganizationMember",
    "Project",
    "ProjectMember",
    "Notification",
    "UserActivity",
    "UserSession",
    "SharedResource",
    "ProjectComment",
    "LearningSignal",
    "OptimizationExperiment",
    "SecurityIncident",
    "ResourceRecommendation",
]
