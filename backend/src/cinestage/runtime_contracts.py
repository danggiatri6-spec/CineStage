"""Deployment-neutral runtime capability contract shared by desktop and cloud clients.

This module describes a selected runtime; it does not start processes, discover
cloud workers, or grant authorization. Concrete local/remote adapters must
implement health and capability reporting at their trust boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable


DeploymentKind = Literal["desktop_local", "cloud_remote"]


@dataclass(frozen=True, slots=True)
class RuntimeCapability:
    name: str
    available: bool
    reason: str | None = None

    def __post_init__(self) -> None:
        if not self.name or self.name.strip() != self.name:
            raise ValueError("capability name must be non-empty and trimmed")
        if self.available and self.reason:
            raise ValueError("available capability cannot carry an unavailable reason")
        if not self.available and not self.reason:
            raise ValueError("unavailable capability must explain why")


@dataclass(frozen=True, slots=True)
class RuntimeDescriptor:
    runtime_id: str
    deployment: DeploymentKind
    version: str
    capabilities: tuple[RuntimeCapability, ...]
    project_format_version: str
    engine_id: str = "celstudio"

    def __post_init__(self) -> None:
        for name in ("runtime_id", "version", "project_format_version", "engine_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")
        if self.deployment not in ("desktop_local", "cloud_remote"):
            raise ValueError("deployment must be desktop_local or cloud_remote")
        if not isinstance(self.capabilities, tuple) or any(
            not isinstance(item, RuntimeCapability) for item in self.capabilities
        ):
            raise TypeError("capabilities must be a tuple of RuntimeCapability records")
        names = [item.name for item in self.capabilities]
        if len(names) != len(set(names)):
            raise ValueError("runtime capability names must be unique")
        if self.engine_id != "celstudio":
            raise ValueError("native runtime engine must remain celstudio")

    def supports(self, capability: str) -> bool:
        return any(item.name == capability and item.available for item in self.capabilities)

    def unavailable_reason(self, capability: str) -> str | None:
        for item in self.capabilities:
            if item.name == capability:
                return None if item.available else item.reason
        return "capability was not declared by this runtime"


@dataclass(frozen=True, slots=True)
class RuntimeHealth:
    healthy: bool
    checked_at: str
    message: str | None = None

    def __post_init__(self) -> None:
        from datetime import datetime
        if not isinstance(self.healthy, bool):
            raise TypeError("healthy must be a boolean")
        try:
            parsed = datetime.fromisoformat(self.checked_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError("timestamp must include a timezone offset")
        except (AttributeError, ValueError) as exc:
            raise ValueError("checked_at must be an ISO-8601 timestamp") from exc


@runtime_checkable
class RuntimeAdapter(Protocol):
    def describe(self) -> RuntimeDescriptor:
        """Return an explicit, non-inferred runtime capability descriptor."""
        ...

    def health(self) -> RuntimeHealth:
        """Return the runtime health without exposing local filesystem paths."""
        ...
