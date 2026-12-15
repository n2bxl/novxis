"""Source- and renderer-independent evidence session primitives."""

from novxis.session.orchestration import EvidenceSession, SessionOperationError, SessionSnapshot
from novxis.session.ports import (
    CancellationToken, EvidenceProcessor, EvidenceSource, FrameDisposition,
    ProcessorView, SourceReport,
)
from novxis.session.clock import ReplayClock, RuntimeClock, TimestampRegressionError
from novxis.session.identity import (
    RecordingFingerprint, ReplaySelection, create_replay_metadata,
    derive_replay_scope, fingerprint_recording,
)
from novxis.session.diagnostics import (
    DiagnosticCode,
    DiagnosticSeverity,
    SessionDiagnostic,
)
from novxis.session.models import (
    AcquisitionOutcome,
    ObservationScope,
    RetentionPolicy,
    SessionMetadata,
    SessionStatus,
    SourceDescriptor,
    SourceKind,
    StopReason,
)

__all__ = [
    "AcquisitionOutcome",
    "EvidenceSession",
    "SessionOperationError",
    "SessionSnapshot",
    "CancellationToken",
    "EvidenceProcessor",
    "EvidenceSource",
    "FrameDisposition",
    "ProcessorView",
    "SourceReport",
    "ReplayClock",
    "RuntimeClock",
    "TimestampRegressionError",
    "RecordingFingerprint",
    "ReplaySelection",
    "create_replay_metadata",
    "derive_replay_scope",
    "fingerprint_recording",
    "DiagnosticCode",
    "DiagnosticSeverity",
    "ObservationScope",
    "RetentionPolicy",
    "SessionDiagnostic",
    "SessionMetadata",
    "SessionStatus",
    "SourceDescriptor",
    "SourceKind",
    "StopReason",
]
