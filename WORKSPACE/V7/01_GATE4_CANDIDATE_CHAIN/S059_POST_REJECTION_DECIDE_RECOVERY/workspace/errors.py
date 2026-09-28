"""Typed fail-closed errors used by the Workspace."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass
class WorkspaceError(Exception):
    message: str
    verdict: str
    code: str
    phase: Optional[str] = None
    details: Optional[dict] = None

    def __str__(self) -> str:
        return self.message


class ScopeViolation(WorkspaceError):
    def __init__(self, message: str, *, details: Optional[dict] = None):
        super().__init__(message, "FAILED_SCOPE_VIOLATION", "SCOPE_VIOLATION", details=details)


class ContractError(WorkspaceError):
    def __init__(self, message: str, *, details: Optional[dict] = None):
        super().__init__(message, "BLOCKED_CONTRACT_INVALID", "CONTRACT_INVALID", details=details)


class EvidenceError(WorkspaceError):
    def __init__(self, message: str, *, details: Optional[dict] = None):
        super().__init__(message, "BLOCKED_MISSING_EVIDENCE", "MISSING_EVIDENCE", details=details)


class ProviderUnavailable(WorkspaceError):
    def __init__(self, message: str, *, details: Optional[dict] = None):
        super().__init__(message, "BLOCKED_PROVIDER_UNAVAILABLE", "PROVIDER_UNAVAILABLE", details=details)


class ProviderQuota(WorkspaceError):
    def __init__(self, message: str, *, details: Optional[dict] = None):
        super().__init__(message, "BLOCKED_QUOTA", "PROVIDER_QUOTA", details=details)


class ProviderProtocolError(WorkspaceError):
    def __init__(self, message: str, *, details: Optional[dict] = None):
        super().__init__(message, "BLOCKED_PROVIDER_PROTOCOL", "PROVIDER_PROTOCOL", details=details)


class VerificationError(WorkspaceError):
    def __init__(self, message: str, *, device: bool = False, details: Optional[dict] = None):
        verdict = "FAILED_DEVICE_VERIFICATION" if device else "FAILED_DESKTOP_VERIFICATION"
        code = "DEVICE_VERIFICATION" if device else "DESKTOP_VERIFICATION"
        super().__init__(message, verdict, code, details=details)
