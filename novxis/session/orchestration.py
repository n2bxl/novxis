"""Headless one-shot replay orchestration, independent of protocol and UI code."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from novxis.capture.frame import CapturedFrame
from novxis.session.clock import ReplayClock, TimestampRegressionError
from novxis.session.diagnostics import DiagnosticCode, SessionDiagnostic
from novxis.session.models import (
    AcquisitionOutcome, SessionMetadata, SessionStatus, SourceKind, StopReason,
)
from novxis.session.ports import (
    CancellationToken, EvidenceProcessor, EvidenceSource, FrameDisposition,
    ProcessorView, SourceReport,
)


_ACTIVE = (SessionStatus.STARTING, SessionStatus.INGESTING)
_TERMINAL = (SessionStatus.COMPLETED, SessionStatus.STOPPED, SessionStatus.FAILED)


class SessionOperationError(RuntimeError):
    """Safe operation failure; no raw adapter exception text."""

    def __init__(self, code: DiagnosticCode = DiagnosticCode.INVALID_OPERATION) -> None:
        self.diagnostic = SessionDiagnostic(code)
        super().__init__(self.diagnostic.message)


@dataclass(frozen=True, slots=True)
class SessionSnapshot:
    metadata: SessionMetadata
    outcome: AcquisitionOutcome
    bounds: ReplayClock
    as_of: Decimal | None
    accepted_frames: int
    rejected_frames: int
    source_lost_frames: int | None
    diagnostics: tuple[SessionDiagnostic, ...]
    view: ProcessorView

    def __post_init__(self) -> None:
        """Validate the public snapshot boundary, not only orchestrator output."""
        for value, expected in (
            (self.metadata, SessionMetadata), (self.outcome, AcquisitionOutcome),
            (self.bounds, ReplayClock), (self.view, ProcessorView),
        ):
            if type(value) is not expected:
                raise ValueError("snapshot components must be typed immutable values")
        for value in (self.accepted_frames, self.rejected_frames):
            if type(value) is not int or value < 0:
                raise ValueError("snapshot frame counts must be nonnegative integers")
        if self.source_lost_frames is not None and (
            type(self.source_lost_frames) is not int or self.source_lost_frames < 0
        ):
            raise ValueError("snapshot loss must be a nonnegative integer or None")
        if type(self.diagnostics) is not tuple or any(
            type(item) is not SessionDiagnostic for item in self.diagnostics
        ):
            raise ValueError("snapshot diagnostics must be a tuple of descriptors")
        last = self.bounds.last_timestamp
        if (self.accepted_frames == 0) != (last is None):
            raise ValueError("snapshot accepted count must agree with observation bounds")
        if last is None:
            if self.as_of is not None:
                raise ValueError("empty snapshot cannot have an evaluation timestamp")
        elif (
            type(self.as_of) is not Decimal or not self.as_of.is_finite()
            or self.as_of < last
        ):
            raise ValueError("snapshot evaluation must be finite and at or after the last accepted frame")

    @property
    def incomplete(self) -> bool:
        """Known omission or unknown source-loss status, not network coverage."""
        return (
            self.outcome.reason is not StopReason.END_OF_SOURCE
            or self.rejected_frames > 0
            or self.source_lost_frames != 0
            or self.view.omitted_records > 0
        )

    def semantic_key(self) -> tuple:
        """Exclude runtime identity; retain policy, time, outcome and evidence."""
        return (
            self.metadata.source, self.metadata.scope, self.metadata.retention,
            self.outcome, self.bounds, self.as_of, self.accepted_frames,
            self.rejected_frames, self.source_lost_frames, self.diagnostics,
            self.view,
        )


class EvidenceSession:
    """One-shot, synchronous replay with delegated processing.

    The application serializes calls on one owner/worker. Only the external
    cancellation token is thread-safe. stop/close may be requested reentrantly
    during acquisition; active close is deferred until start finishes cleanup.
    No locks are held across adapter calls. Snapshots are terminal-only.
    Factories must return fresh independent adapters for each execution.
    """

    def __init__(
        self, metadata: SessionMetadata, *,
        source_factory: Callable[[SessionMetadata], EvidenceSource],
        processor_factory: Callable[[SessionMetadata], EvidenceProcessor],
        cancellation: CancellationToken | None = None,
    ) -> None:
        if not isinstance(metadata, SessionMetadata) or metadata.source.kind is not SourceKind.REPLAY:
            raise ValueError("EvidenceSession requires replay metadata")
        if not callable(source_factory) or not callable(processor_factory):
            raise ValueError("source and processor factories must be callable")
        if cancellation is not None and not isinstance(cancellation, CancellationToken):
            raise ValueError("cancellation must be a CancellationToken")
        self._metadata = metadata
        self._source_factory = source_factory
        self._processor_factory = processor_factory
        self._cancellation = cancellation if cancellation is not None else CancellationToken()
        self._status = SessionStatus.INITIALIZED
        self._outcome: AcquisitionOutcome | None = None
        self._source: EvidenceSource | None = None
        self._processor: EvidenceProcessor | None = None
        self._opened = False
        self._consistent = True
        self._close_requested = False
        self._querying = False
        self._closing = False
        self._bounds = ReplayClock()
        self._ordered = ReplayClock()
        self._accepted = 0
        self._rejected = 0
        self._source_loss: int | None = None
        self._diagnostics: dict[DiagnosticCode, SessionDiagnostic] = {}

    @property
    def metadata(self) -> SessionMetadata:
        return self._metadata

    @property
    def status(self) -> SessionStatus:
        return self._status

    @property
    def outcome(self) -> AcquisitionOutcome | None:
        return self._outcome

    @property
    def diagnostics(self) -> tuple[SessionDiagnostic, ...]:
        """Safe acquisition diagnostics, even when no snapshot is available."""
        return tuple(self._diagnostics.values())

    def _record(self, code: DiagnosticCode) -> None:
        self._diagnostics.setdefault(code, SessionDiagnostic(code))

    def _state_failure(self) -> StopReason:
        self._consistent = False
        self._record(DiagnosticCode.STATE_FAILURE)
        return StopReason.STATE_ERROR

    def _run(self) -> StopReason:
        try:
            self._processor = self._processor_factory(self._metadata)
            if not all(callable(getattr(self._processor, name, None)) for name in ("apply", "read_view")):
                return self._state_failure()
        except Exception:
            return self._state_failure()
        if self._cancellation.requested:
            return StopReason.USER_REQUEST
        try:
            self._source = self._source_factory(self._metadata)
            if not all(callable(getattr(self._source, name, None)) for name in ("open", "read", "report", "close")):
                raise ValueError("invalid source adapter")
            if self._cancellation.requested:
                return StopReason.USER_REQUEST
            self._source.open(self._cancellation)
            self._opened = True
        except Exception:
            self._record(DiagnosticCode.SOURCE_OPEN_FAILED)
            return StopReason.SOURCE_ERROR
        if self._cancellation.requested:
            return StopReason.USER_REQUEST
        self._status = SessionStatus.INGESTING
        while not self._cancellation.requested:
            try:
                frame = self._source.read(self._cancellation)
            except Exception:
                self._record(DiagnosticCode.SOURCE_READ_FAILED)
                return StopReason.SOURCE_ERROR
            if self._cancellation.requested:
                return StopReason.USER_REQUEST
            if frame is None:
                return StopReason.END_OF_SOURCE
            if not isinstance(frame, CapturedFrame):
                self._record(DiagnosticCode.SOURCE_READ_FAILED)
                return StopReason.SOURCE_ERROR
            if frame.interface != self._metadata.scope.interface:
                self._record(DiagnosticCode.SCOPE_MISMATCH)
                return StopReason.POLICY_ERROR
            try:
                ordered = self._ordered.advance(frame.timestamp)
                candidate = self._bounds.advance(frame.timestamp)
            except TimestampRegressionError:
                self._record(DiagnosticCode.TIMESTAMP_REGRESSION)
                return StopReason.POLICY_ERROR
            except ValueError:
                self._record(DiagnosticCode.INVALID_TIMESTAMP)
                return StopReason.POLICY_ERROR
            try:
                disposition = self._processor.apply(frame)
            except Exception:
                return self._state_failure()
            if disposition is FrameDisposition.APPLIED:
                self._bounds = candidate
                self._accepted += 1
            elif disposition is FrameDisposition.REJECTED or disposition is FrameDisposition.UNSUPPORTED:
                self._rejected += 1
                self._record(
                    DiagnosticCode.MALFORMED_FRAME if disposition is FrameDisposition.REJECTED
                    else DiagnosticCode.UNSUPPORTED_FRAME
                )
            else:
                return self._state_failure()
            # Cleanly rejected frames still participate in strict source order.
            self._ordered = ordered
        return StopReason.USER_REQUEST

    def _report_source(self) -> bool:
        if not self._opened:
            return True
        try:
            report = self._source.report()
            if type(report) is not SourceReport:
                raise ValueError("invalid source report")
            self._source_loss = report.lost_frames
        except Exception:
            self._record(DiagnosticCode.SOURCE_REPORT_FAILED)
            return False
        if self._source_loss:
            self._record(DiagnosticCode.SOURCE_LOSS)
        return True

    def _release_source(self) -> bool:
        if self._source is None:
            return True
        try:
            self._source.close()
        except Exception:
            self._record(DiagnosticCode.SOURCE_CLOSE_FAILED)
            return False
        self._source = None
        self._opened = False
        return True

    @staticmethod
    def _source_failure(reason: StopReason) -> StopReason:
        if AcquisitionOutcome(reason).status is SessionStatus.FAILED:
            return reason
        return StopReason.SOURCE_ERROR

    def start(self) -> AcquisitionOutcome:
        if self._status is not SessionStatus.INITIALIZED:
            raise SessionOperationError()
        self._status = SessionStatus.STARTING
        reason = StopReason.STATE_ERROR
        try:
            reason = self._run()
        except BaseException:
            self._state_failure()
            raise
        finally:
            # Nested cleanup guarantees a close attempt even if report fails
            # with a process-control exception. Such exceptions still escape.
            released = False
            try:
                try:
                    if not self._report_source():
                        reason = self._source_failure(reason)
                except BaseException:
                    reason = self._source_failure(reason)
                    self._record(DiagnosticCode.SOURCE_REPORT_FAILED)
                    raise
                finally:
                    try:
                        released = self._release_source()
                        if not released:
                            reason = self._source_failure(reason)
                    except BaseException:
                        reason = self._source_failure(reason)
                        self._record(DiagnosticCode.SOURCE_CLOSE_FAILED)
                        raise
            finally:
                self._outcome = AcquisitionOutcome(reason)
                self._status = self._outcome.status
                if self._close_requested and released:
                    self._processor = None
                    self._status = SessionStatus.CLOSED
        return self._outcome

    def stop(self) -> None:
        if self._status not in _ACTIVE:
            raise SessionOperationError()
        self._cancellation.request()

    def snapshot(self, after_seconds: Decimal = Decimal(0)) -> SessionSnapshot:
        if (
            self._status not in _TERMINAL or not self._consistent
            or self._querying or self._closing or self._processor is None
        ):
            raise SessionOperationError()
        as_of = self._bounds.as_of(after_seconds)
        self._querying = True
        try:
            try:
                view = self._processor.read_view(as_of)
                if type(view) is not ProcessorView:
                    raise ValueError("invalid processor view")
            except Exception:
                raise SessionOperationError(DiagnosticCode.PROJECTION_FAILED) from None
            diagnostics = self.diagnostics
            if view.omitted_records:
                diagnostics += (SessionDiagnostic(DiagnosticCode.RETENTION_OMISSION),)
            return SessionSnapshot(
                self._metadata, self._outcome, self._bounds, as_of,
                self._accepted, self._rejected, self._source_loss,
                diagnostics, view,
            )
        finally:
            self._querying = False

    def close(self) -> None:
        if self._status is SessionStatus.CLOSED:
            return
        if self._querying or self._closing:
            raise SessionOperationError()
        if self._status in _ACTIVE:
            self._close_requested = True
            self._cancellation.request()
            return
        self._closing = True
        try:
            # Retry an earlier failed cleanup; never claim CLOSED on failure.
            if not self._release_source():
                raise SessionOperationError(DiagnosticCode.SOURCE_CLOSE_FAILED)
            self._processor = None
            self._status = SessionStatus.CLOSED
        finally:
            self._closing = False
