"""Stage 5A.1d: integrated synthetic contract acceptance, not PCAP parity."""

from dataclasses import replace
from decimal import Decimal
import os
import socket
import subprocess
from threading import Thread

import pytest

from novxis.capture.frame import CapturedFrame
from novxis.session import (
    CancellationToken, DiagnosticCode, EvidenceSession, FrameDisposition,
    ProcessorView, ReplayClock, ReplaySelection, RetentionPolicy,
    SessionDiagnostic, SessionOperationError, SessionStatus, SourceReport,
    StopReason, create_replay_metadata, fingerprint_recording,
)


D = Decimal


class SyntheticSource:
    def __init__(self, timestamps):
        self.frames = iter(timestamps)
        self.open_count = 0
        self.close_count = 0

    def open(self, cancellation):
        self.open_count += 1

    def read(self, cancellation):
        t = next(self.frames, None)
        return None if t is None else CapturedFrame(D(t), "synthetic", b"", 0)

    def report(self):
        return SourceReport(0)

    def close(self):
        self.close_count += 1


class SyntheticProcessor:
    """Bounded test double only; does not implement real protocol retention."""

    def __init__(self, metadata):
        self.limit = metadata.retention.max_arp_bindings
        self.records = []
        self.omitted = 0

    def apply(self, frame):
        if len(self.records) == self.limit:
            self.records.pop(0)
            self.omitted += 1
        self.records.append(frame.timestamp)
        return FrameDisposition.APPLIED

    def read_view(self, as_of):
        return ProcessorView(tuple(
            ("192.0.2.1", str(t), "expired" if as_of >= t + 60 else "fresh")
            for t in self.records
        ), self.omitted)


def meta(run="run-a", *, section=0, limit=2):
    return create_replay_metadata(
        run, fingerprint_recording([b"synthetic", b" fixture"]),
        ReplaySelection("synthetic", recorded_interface=(section, 0)),
        RetentionPolicy(max_arp_bindings=limit),
    )


def session_for(timestamps=("1.000000001", "1.000000001", "2.000000002"),
                *, metadata=None, token=None):
    source = SyntheticSource(timestamps)
    session = EvidenceSession(
        meta() if metadata is None else metadata,
        source_factory=lambda m: source,
        processor_factory=SyntheticProcessor,
        cancellation=token,
    )
    return session, source


def test_composed_replay_reproducibility_and_scope_separation():
    a, _ = session_for(metadata=meta("run-a"))
    b, _ = session_for(metadata=meta("run-b"))
    c, _ = session_for(metadata=meta("run-c", section=1))
    for session in (a, b, c):
        assert session.start().reason is StopReason.END_OF_SOURCE
    original = a.snapshot()
    future = a.snapshot(D(120))
    assert original == a.snapshot()
    assert original.semantic_key() == b.snapshot().semantic_key()
    assert original.semantic_key() != c.snapshot().semantic_key()
    assert original.view.records == c.snapshot().view.records
    assert a.metadata.scope.scope_id != c.metadata.scope.scope_id
    assert original.bounds.first_timestamp == D("1.000000001")
    assert original.as_of == D("2.000000002")
    assert all(row[-1] == "expired" for row in future.view.records)
    assert all(row[-1] == "fresh" for row in original.view.records)
    assert original.accepted_frames == 3
    assert original.view.omitted_records == 1
    assert original.incomplete
    assert future.view.omitted_records == original.view.omitted_records
    assert DiagnosticCode.RETENTION_OMISSION in {d.code for d in original.diagnostics}
    a.close()
    assert original.semantic_key() == b.snapshot().semantic_key()
    assert b.status is SessionStatus.COMPLETED
    b.close()
    c.close()


def test_no_network_or_os_command_during_synthetic_replay(monkeypatch):
    calls = []

    def forbidden(*args, **kwargs):
        calls.append("external operation")
        raise AssertionError("offline replay must not invoke external operations")

    with monkeypatch.context() as patch:
        for obj, name in (
            (socket, "socket"), (socket, "getaddrinfo"),
            (socket, "gethostbyname"), (socket, "create_connection"),
            (subprocess, "Popen"), (subprocess, "run"), (os, "system"),
        ):
            patch.setattr(obj, name, forbidden)
        session, source = session_for()
        assert session.start().reason is StopReason.END_OF_SOURCE
        assert session.snapshot().accepted_frames == 3
        session.close()
    assert calls == []
    assert source.open_count == source.close_count == 1


def test_cross_thread_token_request_while_owner_is_in_read():
    token = CancellationToken()
    session, source = session_for(token=token)
    read = source.read
    worker = Thread(target=token.request, daemon=True)

    def cancel_then_read(cancellation):
        worker.start()
        worker.join(timeout=5)
        assert not worker.is_alive()
        return read(cancellation)

    source.read = cancel_then_read
    assert session.start().reason is StopReason.USER_REQUEST
    assert token.requested
    assert session.snapshot().accepted_frames == 0
    assert source.close_count == 1
    session.close()


def test_cancel_after_eof_during_reporting_does_not_rewrite_outcome():
    token = CancellationToken()
    session, source = session_for(token=token)

    def report():
        token.request()
        return SourceReport(0)

    source.report = report
    assert session.start().reason is StopReason.END_OF_SOURCE
    assert session.snapshot().accepted_frames == 3
    assert source.close_count == 1
    session.close()


def test_interrupt_during_reporting_still_attempts_source_close():
    session, source = session_for()

    def report():
        raise KeyboardInterrupt()

    source.report = report
    with pytest.raises(KeyboardInterrupt):
        session.start()
    assert session.status is SessionStatus.FAILED
    assert session.outcome.reason is StopReason.SOURCE_ERROR
    assert source.close_count == 1
    snap = session.snapshot()
    assert snap.accepted_frames == 3 and snap.incomplete
    assert DiagnosticCode.SOURCE_REPORT_FAILED in {d.code for d in snap.diagnostics}
    session.close()


def test_invalid_report_does_not_hide_consistent_evidence():
    session, source = session_for()
    source.report = lambda: {"lost_frames": 0}
    assert session.start().reason is StopReason.SOURCE_ERROR
    snap = session.snapshot()
    assert snap.source_lost_frames is None
    assert snap.accepted_frames == 3 and snap.incomplete
    assert source.close_count == 1
    session.close()


def test_projection_reentrancy_rejected_without_closing_session():
    holder = {}

    class ReentrantProcessor(SyntheticProcessor):
        def read_view(self, as_of):
            session = holder["session"]
            for operation in (session.snapshot, session.close):
                with pytest.raises(SessionOperationError):
                    operation()
            return super().read_view(as_of)

    source = SyntheticSource(["1"])
    session = EvidenceSession(
        meta(), source_factory=lambda m: source,
        processor_factory=ReentrantProcessor,
    )
    holder["session"] = session
    session.start()
    assert session.snapshot() == session.snapshot()
    assert session.status is SessionStatus.COMPLETED
    session.close()


@pytest.mark.parametrize("field,bad", [
    ("metadata", {}),
    ("outcome", "completed"),
    ("bounds", (D(1), D(2))),
    ("view", []),
    ("diagnostics", [SessionDiagnostic(DiagnosticCode.MALFORMED_FRAME)]),
    ("diagnostics", ("raw error",)),
    ("accepted_frames", True),
    ("rejected_frames", -1),
    ("source_lost_frames", False),
    ("as_of", D("NaN")),
    ("as_of", D(0)),
    ("as_of", None),
    ("as_of", 3.0),
    ("accepted_frames", 0),
    ("bounds", ReplayClock()),
])
def test_public_snapshot_rejects_invalid_or_mutable_values(field, bad):
    session, _ = session_for()
    session.start()
    snap = session.snapshot()
    with pytest.raises(ValueError):
        replace(snap, **{field: bad})
    session.close()


def test_empty_snapshot_cannot_claim_a_time_or_accepted_frame():
    session, _ = session_for(())
    session.start()
    snap = session.snapshot()
    for change in ({"as_of": D(0)}, {"accepted_frames": 1}):
        with pytest.raises(ValueError):
            replace(snap, **change)
    session.close()
