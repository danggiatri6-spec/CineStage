"""Persistent, auditable Director Execution Engine."""
from .models import ExecutionJob, JobAttempt, JobStatus
from .store import JobStore, JobConflictError, JobNotFoundError
from .providers import GenerationProvider, ProviderSubmission, ProviderStatus, MockGenerationProvider
from .service import ExecutionService, AuthorizationError, ExecutionRejectedError
from .scorpio_ai import (
    ScorpioAIConfig, ScorpioAIProvider, ScorpioAIConfigurationError,
    ScorpioAIIntegrationPending,
)

__all__ = [
    "ExecutionJob", "JobAttempt", "JobStatus", "JobStore", "JobConflictError",
    "JobNotFoundError", "GenerationProvider", "ProviderSubmission", "ProviderStatus",
    "MockGenerationProvider", "ExecutionService", "AuthorizationError",
    "ExecutionRejectedError", "ScorpioAIConfig", "ScorpioAIProvider",
    "ScorpioAIConfigurationError", "ScorpioAIIntegrationPending",
]
