"""Initial synchronous replay ports; adapters own acquisition and evidence."""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from threading import Event
from typing import Protocol

from novxis.capture.frame import CapturedFrame


class CancellationToken:
    """One-way, thread-safe cooperative stop request; never a forced interrupt."""

    def __init__(self) -> None:
        self._event = Event()

    def request(self) -> None:
        self._event.set()

    @property
    def requested(self) -> bool:
        return self._event.is_set()


class FrameDisposition(StrEnum):
    APPLIED = "applied"
    REJECTED = "rejected"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True, slots=True)
class SourceReport:
    """Known source loss, or None when unavailable; not capture completeness."""

    lost_frames: int | None = None

    def __post_init__(self) -> None:
        if self.lost_frames is not None and (
            type(self.lost_frames) is not int or self.lost_frames < 0
        ):
            raise ValueError("lost_frames must be a nonnegative integer or None")


@dataclass(frozen=True, slots=True)
class ProcessorView:
    """Minimal immutable read-view for the headless checkpoint.

    Records are synthetic, sanitized evidence descriptors, not raw packets
    or a production graph schema. Real typed graph projections replace or
    extend this narrow boundary in the shared-processing checkpoint.
    """

    records: tuple[tuple[str, ...], ...] = field(default=(), repr=False)
    omitted_records: int = 0

    def __post_init__(self) -> None:
        if type(self.records) is not tuple or any(
            type(record) is not tuple or any(type(value) is not str for value in record)
            for record in self.records
        ):
            raise ValueError("records must be tuples of immutable string descriptors")
        if type(self.omitted_records) is not int or self.omitted_records < 0:
            raise ValueError("omitted_records must be a nonnegative integer")


class EvidenceSource(Protocol):
    """One owned source, already configured for the declared replay selection.

    open/read may cooperate with the token. read returns None at EOF or
    in response to a requested cancellation (checked before EOF).
    close must be safe after a partially failed open and safe to retry after
    failure. report is called after acquisition and before close, if opened.
    """

    def open(self, cancellation: CancellationToken) -> None: ...
    def read(self, cancellation: CancellationToken) -> CapturedFrame | None: ...
    def report(self) -> SourceReport: ...
    def close(self) -> None: ...


class EvidenceProcessor(Protocol):
    """One independent scoped store per session; no shared mutable state.

    APPLIED means a consistent mutation boundary; REJECTED means a clean
    malformed-frame rejection, UNSUPPORTED a clean unsupported-frame rejection.
    Both require no state mutation. An exception
    or invalid disposition is treated conservatively as an uncertain mutation.
    read_view is a read-only query, never TTL pruning or destructive evaluation.
    """

    def apply(self, frame: CapturedFrame) -> FrameDisposition: ...
    def read_view(self, as_of: Decimal | None) -> ProcessorView: ...
