"""Persistent, auditable Director Execution Engine."""
from .models import ExecutionJob, JobAttempt, JobAttemptStatus, JobStatus
from .store import JobStore, JobConflictError, JobNotFoundError
from .providers import GenerationProvider, ProviderSubmission, ProviderStatus, MockGenerationProvider
from .comfyui_provider import ComfyUIProvider, UrllibComfyUIClient
from .ltx_provider import LtxVideoProvider, UrllibLtxClient
from .ltx_output import LocalGeneratedVideoStore, LtxOutputPersister
from .workflow_templates import WorkflowTemplate, WorkflowPort, WorkflowDependency, import_comfyui_workflow
from .service import ExecutionService, AuthorizationError, ExecutionRejectedError
from .leases import LeaseHeartbeat
from .worker import ExecutionBackend, ExecutionWorker, LocalExecutionBackend
from .principal import ExecutionPrincipal, ExecutionAuthenticator, require_execution_principal, require_execution_scope
from .oidc import OIDCConfig, OIDCJWTAuthenticator, OIDCConfigurationError
from .scene_detection import SceneFrame, SceneDetectionResult, detect_scenes_and_contact_sheet
from .scene_review import ContinuityFinding, ContinuityReview, RemoteVLMClient, review_contact_sheet
from .scene_worker import SceneReviewTask, SceneReviewTaskRepository, ContactSheetPublisher, SceneReviewWorkerLimits, SceneReviewWorker
from .scene_store import SQLiteSceneReviewTaskRepository, SceneReviewTaskConflict, SceneReviewTaskNotFound
from .scorpio_ai import (
    ScorpioAIConfig, ScorpioAIProvider, ScorpioAIConfigurationError,
    ScorpioAIIntegrationPending,
)

__all__ = [
    "SceneFrame", "SceneDetectionResult", "detect_scenes_and_contact_sheet", "SQLiteSceneReviewTaskRepository", "SceneReviewTaskConflict", "SceneReviewTaskNotFound", "ContinuityFinding", "ContinuityReview", "RemoteVLMClient", "review_contact_sheet", "SceneReviewTask", "SceneReviewTaskRepository", "ContactSheetPublisher", "SceneReviewWorkerLimits", "SceneReviewWorker", "ExecutionJob", "JobAttempt", "JobAttemptStatus", "JobStatus", "JobStore", "JobConflictError",
    "JobNotFoundError", "GenerationProvider", "ProviderSubmission", "ProviderStatus",
    "MockGenerationProvider", "ComfyUIProvider", "UrllibComfyUIClient", "LtxVideoProvider", "UrllibLtxClient", "LocalGeneratedVideoStore", "LtxOutputPersister", "WorkflowTemplate", "WorkflowPort", "WorkflowDependency", "import_comfyui_workflow", "ExecutionService", "ExecutionBackend", "ExecutionWorker", "LocalExecutionBackend", "AuthorizationError", "LeaseHeartbeat",
    "ExecutionRejectedError", "ExecutionPrincipal", "ExecutionAuthenticator", "require_execution_principal", "require_execution_scope", "ScorpioAIConfig", "ScorpioAIProvider",
    "ScorpioAIConfigurationError", "ScorpioAIIntegrationPending", "OIDCConfig", "OIDCJWTAuthenticator", "OIDCConfigurationError",
]
