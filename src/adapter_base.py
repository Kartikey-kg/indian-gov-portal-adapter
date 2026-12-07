"""Base classes and contracts for portal reverse-engineering adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any


class EndpointStatus(str, Enum):
    """Tracks whether a portal endpoint's request/response shape is confirmed."""

    VERIFIED = "verified"
    PENDING_CAPTURE = "pending_capture"


class AdapterMode(str, Enum):
    """Execution mode: offline sandbox fixtures or live HTTP calls."""

    SANDBOX = "sandbox"
    LIVE = "live"


class PendingCaptureError(NotImplementedError):
    """Raised when an endpoint is marked pending_capture so callers never guess."""

    def __init__(self, endpoint_name: str) -> None:
        self.endpoint_name = endpoint_name
        super().__init__(
            f"Endpoint '{endpoint_name}' is marked 'pending_capture'. "
            "Refusing to stub or guess an unverified response shape."
        )


@dataclass(frozen=True)
class EndpointSpec:
    """Metadata describing a reverse-engineered portal endpoint."""

    name: str
    method: str
    path: str
    status: EndpointStatus
    requires_auth: bool = False
    notes: str = ""


class PortalAdapter(ABC):
    """Base adapter enforcing sandbox/live separation and explicit 501 guards."""

    ENDPOINTS: dict[str, EndpointSpec] = {}

    def __init__(self, mode: AdapterMode | str = AdapterMode.SANDBOX) -> None:
        self.mode = AdapterMode(mode)

    def require_verified(self, endpoint_name: str) -> EndpointSpec:
        """Return endpoint spec or raise PendingCaptureError if unverified."""
        spec = self.ENDPOINTS.get(endpoint_name)
        if spec is None:
            raise KeyError(f"Unknown endpoint: {endpoint_name}")
        if spec.status != EndpointStatus.VERIFIED:
            raise PendingCaptureError(endpoint_name)
        return spec

    @abstractmethod
    def search_cases(self, state_code: str, query: str) -> dict[str, Any]:
        """Search public case records using either sandbox fixtures or live HTTP."""
