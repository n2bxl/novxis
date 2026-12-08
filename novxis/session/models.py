"""Immutable configuration and outcome values for an evidence session.

Stage 5A.1a only: no acquisition, clock, identity generation, lifecycle
execution, packet processing, or renderer integration.
"""

from dataclasses import dataclass, field
from enum import StrEnum
import re


_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")


def _identifier(value: str, name: str) -> None:
    if not isinstance(value, str) or _ID.fullmatch(value) is None:
        raise ValueError(f"{name} must be a nonempty opaque identifier (max 128 characters)")


def _interface(value: str) -> None:
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or (
        not value.isprintable() or value != value.strip()
    ):
        raise ValueError("interface must be a nonempty printable label (max 128 characters)")


class SourceKind(StrEnum):
    LIVE = "live"
    REPLAY = "replay"


class SessionStatus(StrEnum):
    INITIALIZED = "initialized"
    STARTING = "starting"
    INGESTING = "ingesting"
    COMPLETED = "completed"
    STOPPED = "stopped"
    FAILED = "failed"
    CLOSED = "closed"


class StopReason(StrEnum):
    END_OF_SOURCE = "end_of_source"
    COUNT_LIMIT = "count_limit"
    TIME_LIMIT = "time_limit"
    USER_REQUEST = "user_request"
    SOURCE_ERROR = "source_error"
    STATE_ERROR = "state_error"
    POLICY_ERROR = "policy_error"


@dataclass(frozen=True, slots=True)
class SourceDescriptor:
    """Local source identity, not a source handle or network identity.

    The caller supplies an opaque ID. Digest derivation and verification
    belong to 5A.1b; no file paths or live OS queries are needed here.
    """

    kind: SourceKind
    source_id: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.kind, SourceKind):
            raise ValueError("kind must be a SourceKind")
        _identifier(self.source_id, "source_id")


@dataclass(frozen=True, slots=True)
class ObservationScope:
    """Declared association boundary, not verified network identity.

    One source/interface scope is represented initially. The caller supplies
    its semantic ID; segment selection and key derivation are later work.
    The interface is a label, not proof of recorded interface identity.
    """

    scope_id: str = field(repr=False)
    source_id: str = field(repr=False)
    interface: str = field(repr=False)

    def __post_init__(self) -> None:
        _identifier(self.scope_id, "scope_id")
        _identifier(self.source_id, "source_id")
        _interface(self.interface)


@dataclass(frozen=True, slots=True)
class RetentionPolicy:
    """Requested evidence-count budgets, not active enforcement.

    Defaults mirror the existing receiver limits. These are not complete
    memory budgets or a promise that the producer retains exactly this much.
    The shared-processing increment must implement and audit enforcement.
    """

    max_arp_bindings: int = 256
    max_ndp_claims: int = 128
    max_ndp_unlinked: int = 128
    max_mdns_instances: int = 128

    def __post_init__(self) -> None:
        for name in (
            "max_arp_bindings", "max_ndp_claims",
            "max_ndp_unlinked", "max_mdns_instances",
        ):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True, slots=True)
class SessionMetadata:
    """Immutable session configuration, separate from mutable run state."""

    session_id: str = field(repr=False)
    source: SourceDescriptor
    scope: ObservationScope
    retention: RetentionPolicy = field(default_factory=RetentionPolicy)

    def __post_init__(self) -> None:
        _identifier(self.session_id, "session_id")
        if not isinstance(self.source, SourceDescriptor):
            raise ValueError("source must be a SourceDescriptor")
        if not isinstance(self.scope, ObservationScope):
            raise ValueError("scope must be an ObservationScope")
        if not isinstance(self.retention, RetentionPolicy):
            raise ValueError("retention must be a RetentionPolicy")
        if self.scope.source_id != self.source.source_id:
            raise ValueError("scope must belong to the declared source")


@dataclass(frozen=True, slots=True)
class AcquisitionOutcome:
    """Terminal acquisition reason, retained separately from closure.

    COMPLETED means the requested operation ended normally, not that all
    network evidence was retained. Completeness/loss accounting is later
    work; this value cannot establish it.
    """

    reason: StopReason

    def __post_init__(self) -> None:
        if not isinstance(self.reason, StopReason):
            raise ValueError("reason must be a StopReason")

    @property
    def status(self) -> SessionStatus:
        if self.reason in (
            StopReason.END_OF_SOURCE, StopReason.COUNT_LIMIT,
            StopReason.TIME_LIMIT,
        ):
            return SessionStatus.COMPLETED
        if self.reason is StopReason.USER_REQUEST:
            return SessionStatus.STOPPED
        return SessionStatus.FAILED
