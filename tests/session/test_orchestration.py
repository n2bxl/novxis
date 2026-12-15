"""Synthetic adapter tests; no real capture, OS context or protocol decoding."""

from dataclasses import FrozenInstanceError, replace
from decimal import Decimal

import pytest

from novxis.capture.frame import CapturedFrame
from novxis.session import (
    CancellationToken, DiagnosticCode, EvidenceSession, FrameDisposition,
    ObservationScope, ProcessorView, SessionMetadata, SessionOperationError,
    SessionStatus, SourceDescriptor, SourceKind, SourceReport, StopReason,
)


D = Decimal


def frame(t, interface="synthetic"):
    return CapturedFrame(D(t), interface, b"", 0)


def metadata(run="run-a", scope="scope-a"):
    return SessionMetadata(
        run, SourceDescriptor(SourceKind.REPLAY, "recording"),
        ObservationScope(scope, "recording", "synthetic"),
    )


class Source:
    def __init__(self, frames=(), *, loss=0):
        self.frames = iter(frames)
        self.events = []
        self.loss = loss
        self.open_error = False
        self.report_error = False
        self.close_failures = 0
        self.on_open = lambda: None
        self.on_read = lambda: None

    def open(self, token):
        self.events.append("open")
        self.on_open()
        if self.open_error:
            raise OSError("private path")

    def read(self, token):
        self.events.append("read")
        self.on_read()
        item = next(self.frames, None)
        if isinstance(item, BaseException):
            raise item
        return item

    def report(self):
        self.events.append("report")
        if self.report_error:
            raise OSError("private path")
        return SourceReport(self.loss)

    def close(self):
        self.events.append("close")
        if self.close_failures:
            self.close_failures -= 1
            raise OSError("private path")


class Processor:
    def __init__(self):
        self.applied = []
        self.reject = set()
        self.fail = set()
        self.invalid_disposition = False
        self.projection_error = False
        self.omitted = 0
        self.on_apply = lambda: None

    def apply(self, f):
        if f.timestamp in self.reject:
            return FrameDisposition.REJECTED
        self.applied.append(f.timestamp)
        self.on_apply()
        if f.timestamp in self.fail:
            raise RuntimeError("private state")
        if self.invalid_disposition:
            return "applied"
        return FrameDisposition.APPLIED

    def read_view(self, as_of):
        if self.projection_error:
            raise RuntimeError("private state")
        return ProcessorView(
            tuple((str(t), "expired" if as_of >= t + 60 else "fresh") for t in self.applied),
            self.omitted,
        )


def setup(frames=(), *, source=None, processor=None, meta=None, token=None):
    source = Source(frames) if source is None else source
    processor = Processor() if processor is None else processor
    session = EvidenceSession(
        metadata() if meta is None else meta,
        source_factory=lambda m: source, processor_factory=lambda m: processor,
        cancellation=token,
    )
    return session, source, processor


def codes(snapshot):
    return {d.code for d in snapshot.diagnostics}


def test_successful_replay_lifecycle_and_order():
    session, source, processor = setup([frame("1.1"), frame("1.1"), frame("2.2")])
    observed = []
    source.on_open = lambda: observed.append(session.status)
    processor.on_apply = lambda: observed.append(session.status)
    assert session.status is SessionStatus.INITIALIZED
    assert session.outcome is None
    outcome = session.start()
    assert outcome.reason is StopReason.END_OF_SOURCE
    assert session.status is SessionStatus.COMPLETED
    assert observed == [SessionStatus.STARTING] + [SessionStatus.INGESTING]*3
    assert processor.applied == [D("1.1"), D("1.1"), D("2.2")]
    assert source.events == ["open", "read", "read", "read", "read", "report", "close"]
    snap = session.snapshot()
    assert snap.accepted_frames == 3
    assert snap.rejected_frames == 0
    assert snap.bounds.first_timestamp == D("1.1")
    assert snap.as_of == D("2.2")
    assert not snap.incomplete
    session.close()
    session.close()
    assert session.status is SessionStatus.CLOSED
    assert session.outcome == outcome
    assert source.events.count("close") == 1


def test_empty_replay_has_absent_bounds():
    session, _, _ = setup()
    session.start()
    snap = session.snapshot()
    assert snap.as_of is snap.bounds.first_timestamp is snap.bounds.last_timestamp is None
    assert snap.view.records == ()
    assert snap.accepted_frames == 0
    assert not snap.incomplete
    with pytest.raises(ValueError, match="empty"):
        session.snapshot(D(1))


def test_snapshot_queries_are_non_destructive_and_deeply_immutable():
    session, _, processor = setup([frame(1), frame(2)])
    session.start()
    before = session.snapshot()
    later = session.snapshot(D(120))
    again = session.snapshot()
    assert before == again
    assert later.view.records == (("1", "expired"), ("2", "expired"))
    assert before.view.records == (("1", "fresh"), ("2", "fresh"))
    assert before.bounds == later.bounds
    processor.applied.append(D(3))
    assert before.view.records == (("1", "fresh"), ("2", "fresh"))
    with pytest.raises(FrozenInstanceError):
        before.view.records = ()
    with pytest.raises(FrozenInstanceError):
        before.accepted_frames = 7


def test_semantic_key_excludes_runtime_id_but_not_scope_or_policy():
    a, _, _ = setup([frame(1)], meta=metadata("run-a"))
    b, _, _ = setup([frame(1)], meta=metadata("run-b"))
    c, _, _ = setup([frame(1)], meta=metadata("run-c", "scope-b"))
    different = metadata("run-d")
    different = replace(different, retention=replace(different.retention, max_arp_bindings=1))
    d, _, _ = setup([frame(1)], meta=different)
    for session in (a,b,c,d):
        session.start()
    assert a.snapshot() != b.snapshot()
    assert a.snapshot().semantic_key() == b.snapshot().semantic_key()
    assert a.snapshot().semantic_key() != c.snapshot().semantic_key()
    assert a.snapshot().semantic_key() != d.snapshot().semantic_key()


def test_sessions_receive_fresh_adapters_and_do_not_share_state():
    processors = []
    sources = []
    def processor_factory(meta):
        value = Processor()
        processors.append(value)
        return value
    def source_factory(meta):
        value = Source([frame(1 if meta.session_id == "a" else 2)])
        sources.append(value)
        return value
    a = EvidenceSession(metadata("a"), source_factory=source_factory, processor_factory=processor_factory)
    b = EvidenceSession(metadata("b"), source_factory=source_factory, processor_factory=processor_factory)
    a.start()
    original = a.snapshot()
    b.start()
    assert a.snapshot() == original
    assert processors[0].applied == [D(1)]
    assert processors[1].applied == [D(2)]
    assert sources[0] is not sources[1]


def test_clean_rejection_preserves_accepted_bounds_and_continues():
    processor = Processor()
    processor.reject = {D(2), D(4)}
    session, _, _ = setup([frame(1), frame(2), frame(3), frame(4)], processor=processor)
    session.start()
    snap = session.snapshot()
    assert snap.accepted_frames == snap.rejected_frames == 2
    assert snap.as_of == D(3)
    assert processor.applied == [D(1), D(3)]
    assert snap.incomplete
    assert codes(snap) == {DiagnosticCode.MALFORMED_FRAME}
    assert len(snap.diagnostics) == 1


def test_unsupported_frame_is_not_reported_as_malformed():
    processor = Processor()
    apply = processor.apply
    processor.apply = lambda f: FrameDisposition.UNSUPPORTED if f.timestamp == D(2) else apply(f)
    session, _, _ = setup([frame(1), frame(2), frame(3)], processor=processor)
    session.start()
    snap = session.snapshot()
    assert snap.accepted_frames == 2 and snap.rejected_frames == 1
    assert snap.incomplete
    assert codes(snap) == {DiagnosticCode.UNSUPPORTED_FRAME}


def test_all_rejected_frames_do_not_fabricate_accepted_bounds():
    processor = Processor()
    processor.reject = {D(1)}
    session, _, _ = setup([frame(1)], processor=processor)
    session.start()
    snap = session.snapshot()
    assert snap.as_of is None
    assert snap.accepted_frames == 0 and snap.rejected_frames == 1
    assert snap.incomplete


def test_rejected_frame_still_participates_in_strict_order():
    processor = Processor()
    processor.reject = {D(3)}
    session, _, _ = setup([frame(1), frame(3), frame(2)], processor=processor)
    assert session.start().reason is StopReason.POLICY_ERROR
    assert processor.applied == [D(1)]
    snap = session.snapshot()
    assert snap.as_of == D(1)
    assert DiagnosticCode.TIMESTAMP_REGRESSION in codes(snap)
    assert snap.incomplete


@pytest.mark.parametrize("bad,code", [
    (frame(0), DiagnosticCode.TIMESTAMP_REGRESSION),
    (replace(frame(2), timestamp=D("NaN")), DiagnosticCode.INVALID_TIMESTAMP),
    (replace(frame(2), timestamp=2.0), DiagnosticCode.INVALID_TIMESTAMP),
    (frame(2, "other"), DiagnosticCode.SCOPE_MISMATCH),
    ("not-a-frame", DiagnosticCode.SOURCE_READ_FAILED),
])
def test_invalid_source_frame_never_reaches_processor(bad, code):
    session, source, processor = setup([frame(1), bad, frame(3)])
    assert session.start().status is SessionStatus.FAILED
    assert processor.applied == [D(1)]
    snap = session.snapshot()
    assert snap.as_of == D(1)
    assert snap.incomplete
    assert code in codes(snap)
    assert source.events[-1] == "close"


def test_source_read_failure_retains_consistent_partial_evidence():
    session, source, _ = setup([frame(1), OSError("private path")])
    assert session.start().reason is StopReason.SOURCE_ERROR
    snap = session.snapshot()
    assert snap.accepted_frames == 1 and snap.incomplete
    assert codes(snap) == {DiagnosticCode.SOURCE_READ_FAILED}
    assert "private path" not in repr(snap)
    assert source.events[-2:] == ["report", "close"]


def test_open_failure_cleans_up_and_allows_empty_partial_view():
    source = Source()
    source.open_error = True
    session, _, _ = setup(source=source)
    assert session.start().reason is StopReason.SOURCE_ERROR
    assert source.events == ["open", "close"]
    snap = session.snapshot()
    assert snap.as_of is None and snap.incomplete
    assert codes(snap) == {DiagnosticCode.SOURCE_OPEN_FAILED}


def test_source_factory_failure_has_safe_empty_partial_view():
    def fail(meta):
        raise OSError("private path")
    session = EvidenceSession(metadata(), source_factory=fail, processor_factory=lambda m: Processor())
    assert session.start().reason is StopReason.SOURCE_ERROR
    assert session.snapshot().as_of is None
    assert DiagnosticCode.SOURCE_OPEN_FAILED in codes(session.snapshot())


@pytest.mark.parametrize("mode", ["raise", "invalid"])
def test_uncertain_processor_mutation_blocks_snapshots(mode):
    processor = Processor()
    if mode == "raise":
        processor.fail = {D(2)}
    else:
        processor.on_apply = lambda: setattr(processor, "invalid_disposition", len(processor.applied) == 2)
    session, source, _ = setup([frame(1), frame(2)], processor=processor)
    assert session.start().reason is StopReason.STATE_ERROR
    assert processor.applied == [D(1), D(2)]
    assert source.events[-1] == "close"
    assert DiagnosticCode.STATE_FAILURE in {d.code for d in session.diagnostics}
    with pytest.raises(SessionOperationError):
        session.snapshot()


def test_processor_factory_failure_does_not_open_source():
    calls = []
    def fail(meta):
        raise RuntimeError("private state")
    session = EvidenceSession(metadata(), source_factory=lambda m: calls.append(m), processor_factory=fail)
    assert session.start().reason is StopReason.STATE_ERROR
    assert calls == []
    with pytest.raises(SessionOperationError):
        session.snapshot()


def test_projection_failure_is_safe_and_retryable():
    processor = Processor()
    session, _, _ = setup([frame(1)], processor=processor)
    session.start()
    baseline = session.snapshot()
    processor.projection_error = True
    with pytest.raises(SessionOperationError) as exc:
        session.snapshot(D(120))
    assert exc.value.diagnostic.code is DiagnosticCode.PROJECTION_FAILED
    assert "private state" not in str(exc.value)
    assert session.status is SessionStatus.COMPLETED
    processor.projection_error = False
    assert session.snapshot() == baseline


def test_invalid_projection_type_is_rejected():
    session, _, processor = setup()
    session.start()
    processor.read_view = lambda t: []
    with pytest.raises(SessionOperationError) as exc:
        session.snapshot()
    assert exc.value.diagnostic.code is DiagnosticCode.PROJECTION_FAILED


def test_pre_cancelled_token_does_not_open_source():
    token = CancellationToken()
    token.request()
    session, source, _ = setup([frame(1)], token=token)
    assert session.start().reason is StopReason.USER_REQUEST
    assert source.events == []
    assert session.status is SessionStatus.STOPPED
    assert session.snapshot().incomplete


def test_stop_during_startup():
    session, source, _ = setup([frame(1)])
    source.on_open = session.stop
    assert session.start().reason is StopReason.USER_REQUEST
    assert source.events == ["open", "report", "close"]
    assert session.snapshot().accepted_frames == 0


def test_stop_after_first_atomic_application():
    session, source, processor = setup([frame(1), frame(2)])
    processor.on_apply = session.stop
    assert session.start().reason is StopReason.USER_REQUEST
    assert processor.applied == [D(1)]
    assert session.snapshot().accepted_frames == 1
    assert source.events[-1] == "close"


def test_cancel_during_read_prevents_frame_application():
    token = CancellationToken()
    session, source, processor = setup([frame(1)], token=token)
    source.on_read = token.request
    assert session.start().reason is StopReason.USER_REQUEST
    assert processor.applied == []
    assert session.snapshot().as_of is None


def test_active_close_is_deferred_until_cleanup():
    session, source, processor = setup([frame(1), frame(2)])
    def close_inside_apply():
        session.close()
        assert session.status is SessionStatus.INGESTING
    processor.on_apply = close_inside_apply
    assert session.start().reason is StopReason.USER_REQUEST
    assert session.status is SessionStatus.CLOSED
    assert source.events[-1] == "close"
    with pytest.raises(SessionOperationError):
        session.snapshot()


def test_cleanup_failure_does_not_claim_closed_and_is_retryable():
    source = Source([frame(1)])
    source.close_failures = 2
    session, _, _ = setup(source=source)
    assert session.start().reason is StopReason.SOURCE_ERROR
    assert session.snapshot().accepted_frames == 1
    assert DiagnosticCode.SOURCE_CLOSE_FAILED in codes(session.snapshot())
    with pytest.raises(SessionOperationError) as exc:
        session.close()
    assert exc.value.diagnostic.code is DiagnosticCode.SOURCE_CLOSE_FAILED
    assert session.status is SessionStatus.FAILED
    session.close()
    session.close()
    assert session.status is SessionStatus.CLOSED
    assert source.events.count("close") == 3


def test_cleanup_failure_preserves_primary_policy_failure():
    source = Source([frame(1), frame(0)])
    source.close_failures = 1
    session, _, _ = setup(source=source)
    assert session.start().reason is StopReason.POLICY_ERROR
    assert codes(session.snapshot()) == {
        DiagnosticCode.TIMESTAMP_REGRESSION, DiagnosticCode.SOURCE_CLOSE_FAILED,
    }
    session.close()


def test_report_failure_still_closes_source():
    source = Source([frame(1)])
    source.report_error = True
    session, _, _ = setup(source=source)
    assert session.start().reason is StopReason.SOURCE_ERROR
    assert source.events[-1] == "close"
    assert session.snapshot().source_lost_frames is None
    assert DiagnosticCode.SOURCE_REPORT_FAILED in codes(session.snapshot())


def test_interrupt_propagates_but_closes_and_blocks_uncertain_view():
    session, source, _ = setup([frame(1), KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        session.start()
    assert source.events[-1] == "close"
    assert session.status is SessionStatus.FAILED
    with pytest.raises(SessionOperationError):
        session.snapshot()


@pytest.mark.parametrize("loss,expected", [(None, True), (0, False), (2, True)])
def test_source_loss_and_unknown_are_not_silent(loss, expected):
    session, _, _ = setup(source=Source([frame(1)], loss=loss))
    session.start()
    snap = session.snapshot()
    assert snap.source_lost_frames == loss
    assert snap.incomplete is expected
    assert (DiagnosticCode.SOURCE_LOSS in codes(snap)) is (loss == 2)


def test_retention_omission_is_visible_without_mutating_diagnostics():
    session, _, processor = setup([frame(1)])
    processor.omitted = 3
    session.start()
    before = session.snapshot()
    after = session.snapshot(D(120))
    assert before.view.omitted_records == 3
    assert before.incomplete and after.incomplete
    assert codes(before) == codes(after) == {DiagnosticCode.RETENTION_OMISSION}
    assert before == session.snapshot()


def test_illegal_operations_and_one_shot_lifecycle():
    session, _, _ = setup()
    for operation in (session.stop, session.snapshot):
        with pytest.raises(SessionOperationError):
            operation()
    session.start()
    for operation in (session.start, session.stop):
        with pytest.raises(SessionOperationError):
            operation()
    session.close()
    for operation in (session.start, session.stop, session.snapshot):
        with pytest.raises(SessionOperationError):
            operation()


def test_close_before_start_does_not_create_adapters():
    def forbidden(meta):
        pytest.fail("factory must not run")
    session = EvidenceSession(metadata(), source_factory=forbidden, processor_factory=forbidden)
    session.close()
    session.close()
    assert session.status is SessionStatus.CLOSED
    assert session.outcome is None
    with pytest.raises(SessionOperationError):
        session.start()


def test_snapshot_during_ingestion_is_not_allowed():
    session, _, processor = setup([frame(1)])
    def verify():
        with pytest.raises(SessionOperationError):
            session.snapshot()
    processor.on_apply = verify
    assert session.start().reason is StopReason.END_OF_SOURCE


@pytest.mark.parametrize("bad", [[], (["a"],), (("a", []),), ("a",), ((1,),)])
def test_processor_view_rejects_mutable_or_untyped_records(bad):
    with pytest.raises(ValueError):
        ProcessorView(bad)


@pytest.mark.parametrize("bad", [-1, True, 0.5, "1"])
def test_invalid_loss_and_omission_counts(bad):
    with pytest.raises(ValueError):
        SourceReport(bad)
    with pytest.raises(ValueError):
        ProcessorView(omitted_records=bad)


def test_session_rejects_live_and_untyped_configuration():
    live = replace(metadata(), source=SourceDescriptor(SourceKind.LIVE, "recording"))
    for bad in (None, live):
        with pytest.raises(ValueError):
            EvidenceSession(bad, source_factory=lambda m: Source(), processor_factory=lambda m: Processor())
    with pytest.raises(ValueError):
        EvidenceSession(metadata(), source_factory=None, processor_factory=lambda m: Processor())
    with pytest.raises(ValueError):
        EvidenceSession(metadata(), source_factory=lambda m: Source(), processor_factory=None)
    with pytest.raises(ValueError):
        EvidenceSession(metadata(), source_factory=lambda m: Source(), processor_factory=lambda m: Processor(), cancellation=True)
