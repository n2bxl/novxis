"""Local, versioned replay identity derivation; no source acquisition."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from hashlib import sha256
import json
import re

from novxis.session.models import (
    ObservationScope, RetentionPolicy, SessionMetadata, SourceDescriptor,
    SourceKind, _interface,
)


_DIGEST = re.compile(r"[0-9a-f]{64}")
_SCOPE_DOMAIN = b"novxis:replay-scope:v1\x00"
_MAX_ORDINAL = (1 << 64) - 1


def _ordinal(value: int, name: str) -> None:
    if type(value) is not int or not 0 <= value <= _MAX_ORDINAL:
        raise ValueError(f"{name} must be an unsigned 64-bit integer")


@dataclass(frozen=True, slots=True)
class RecordingFingerprint:
    """SHA-256 of complete immutable recording bytes, kept local."""

    digest: str = field(repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.digest, str) or _DIGEST.fullmatch(self.digest) is None:
            raise ValueError("recording digest must be 64 lowercase hexadecimal characters")

    @property
    def source_id(self) -> str:
        return f"sha256:{self.digest}"


def fingerprint_recording(chunks: Iterable[bytes]) -> RecordingFingerprint:
    """Hash complete recording bytes in order, without buffering the file.

    The caller must supply the complete stable byte stream, and must ensure
    those same bytes are used for replay. This helper does not verify files,
    open paths, or establish interface/segment membership.
    """
    digest = sha256()
    for chunk in chunks:
        if type(chunk) is not bytes:
            raise ValueError("recording chunks must be immutable bytes")
        digest.update(chunk)
    return RecordingFingerprint(digest.hexdigest())


@dataclass(frozen=True, slots=True)
class ReplaySelection:
    """Explicit single-scope selector with global zero-based frame ordinals.

    Range is half-open [start_frame, stop_frame); None means EOF. Equal
    bounds select no frames. recorded_interface is (section, interface)
    ordinal for a source that supports actual interface identifiers.
    Otherwise the label declares a scope and is not verified identity.
    """

    interface: str = field(repr=False)
    start_frame: int = 0
    stop_frame: int | None = None
    recorded_interface: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        _interface(self.interface)
        _ordinal(self.start_frame, "start_frame")
        if self.stop_frame is not None:
            _ordinal(self.stop_frame, "stop_frame")
            if self.stop_frame < self.start_frame:
                raise ValueError("stop_frame must not precede start_frame")
        if self.recorded_interface is not None:
            if type(self.recorded_interface) is not tuple or len(self.recorded_interface) != 2:
                raise ValueError("recorded_interface must be a pair of ordinals")
            for value in self.recorded_interface:
                _ordinal(value, "recorded_interface ordinal")


def derive_replay_scope(
    fingerprint: RecordingFingerprint, selection: ReplaySelection
) -> ObservationScope:
    """Derive a stable local scope key, independent of runtime and policy."""
    if not isinstance(fingerprint, RecordingFingerprint):
        raise ValueError("fingerprint must be a RecordingFingerprint")
    if not isinstance(selection, ReplaySelection):
        raise ValueError("selection must be a ReplaySelection")
    if selection.recorded_interface is None:
        interface_key = ["declared", selection.interface]
    else:
        interface_key = ["recorded", *selection.recorded_interface]
    payload = json.dumps(
        [fingerprint.digest, interface_key, selection.start_frame, selection.stop_frame],
        ensure_ascii=True, separators=(",", ":"),
    ).encode("ascii")
    scope_id = "replay-v1:" + sha256(_SCOPE_DOMAIN + payload).hexdigest()
    return ObservationScope(scope_id, fingerprint.source_id, selection.interface)


def create_replay_metadata(
    session_id: str, fingerprint: RecordingFingerprint, selection: ReplaySelection,
    retention: RetentionPolicy | None = None,
) -> SessionMetadata:
    """Compose metadata; caller supplies a unique runtime session ID."""
    scope = derive_replay_scope(fingerprint, selection)
    source = SourceDescriptor(SourceKind.REPLAY, fingerprint.source_id)
    return SessionMetadata(
        session_id, source, scope,
        RetentionPolicy() if retention is None else retention,
    )
