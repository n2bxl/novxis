"""Synthetic-only identity fixtures; no capture files or private digests."""

from dataclasses import FrozenInstanceError, replace
from hashlib import sha256

import pytest

from novxis.session.identity import (
    RecordingFingerprint, ReplaySelection, create_replay_metadata,
    derive_replay_scope, fingerprint_recording,
)
from novxis.session.models import RetentionPolicy, SourceKind


def fingerprint():
    return fingerprint_recording([b"synthetic recording"])


def test_fingerprint_is_exact_and_chunk_independent():
    assert fingerprint_recording([b"ab", b"", b"c"]) == fingerprint_recording([b"abc"])
    assert fingerprint_recording([b"abc"]).digest == sha256(b"abc").hexdigest()
    assert fingerprint_recording([]).digest == sha256(b"").hexdigest()
    assert fingerprint_recording([b"abc"]) != fingerprint_recording([b"abd"])


@pytest.mark.parametrize("bad", [None, "", "A"*64, "g"*64, "0"*63, "0"*65, 123])
def test_invalid_digest(bad):
    with pytest.raises(ValueError):
        RecordingFingerprint(bad)


@pytest.mark.parametrize("bad", [None, "abc", 1, bytearray(b"abc"), memoryview(b"abc")])
def test_invalid_chunk(bad):
    with pytest.raises(ValueError):
        fingerprint_recording([bad])


def test_canonical_encoding_contract():
    value = RecordingFingerprint("0"*64)
    selection = ReplaySelection("synthetic", 3, 9, (2, 1))
    expected = sha256(
        b'novxis:replay-scope:v1\x00["' + b"0"*64 + b'",["recorded",2,1],3,9]'
    ).hexdigest()
    scope = derive_replay_scope(value, selection)
    assert scope.scope_id == "replay-v1:" + expected
    assert scope.source_id == "sha256:" + "0"*64


def test_same_selection_across_independent_runs():
    selection = ReplaySelection("synthetic", 4, 9, (0, 0))
    a = create_replay_metadata("run-a", fingerprint(), selection)
    b = create_replay_metadata("run-b", fingerprint(), replace(selection), RetentionPolicy(1, 2, 3, 4))
    assert a.session_id != b.session_id
    assert a.source == b.source
    assert a.scope == b.scope
    assert a.retention != b.retention
    assert a.source.kind is SourceKind.REPLAY


def test_selector_changes_isolate_scope():
    f = fingerprint()
    selection = ReplaySelection("synthetic", 4, 9, (0, 0))
    reference = derive_replay_scope(f, selection)
    for other in (
        replace(selection, start_frame=5),
        replace(selection, stop_frame=10),
        replace(selection, stop_frame=None),
        replace(selection, recorded_interface=(1, 0)),
        replace(selection, recorded_interface=(0, 1)),
        replace(selection, recorded_interface=None),
    ):
        assert derive_replay_scope(f, other).scope_id != reference.scope_id
    assert derive_replay_scope(fingerprint_recording([b"other"]), selection).scope_id != reference.scope_id


def test_recorded_interface_label_is_display_only():
    selection = ReplaySelection("first label", recorded_interface=(0, 0))
    a = derive_replay_scope(fingerprint(), selection)
    b = derive_replay_scope(fingerprint(), replace(selection, interface="second label"))
    assert a.scope_id == b.scope_id
    assert a.interface != b.interface


def test_declared_label_is_part_of_scope_and_not_normalized():
    f = fingerprint()
    labels = ["a:b", "a", "café", "cafe", "A:B"]
    assert len({derive_replay_scope(f, ReplaySelection(label)).scope_id for label in labels}) == len(labels)


def test_declared_label_cannot_collide_with_indexed_selector():
    f = fingerprint()
    assert derive_replay_scope(f, ReplaySelection("0:1")).scope_id != derive_replay_scope(
        f, ReplaySelection("0:1", recorded_interface=(0, 1))
    ).scope_id


@pytest.mark.parametrize("field,bad", [
    ("interface", ""), ("interface", " label"), ("interface", "bad\nlabel"),
    ("start_frame", -1), ("start_frame", True), ("start_frame", 1.5),
    ("start_frame", 2**64), ("stop_frame", -1), ("stop_frame", True),
    ("stop_frame", 2**64), ("stop_frame", "9"),
    ("recorded_interface", [0, 1]), ("recorded_interface", (0,)),
    ("recorded_interface", (0, 1, 2)), ("recorded_interface", (True, 0)),
    ("recorded_interface", (-1, 0)), ("recorded_interface", (0, 2**64)),
])
def test_invalid_selection(field, bad):
    with pytest.raises(ValueError):
        replace(ReplaySelection("synthetic"), **{field: bad})


def test_half_open_selection_accepts_empty_and_rejects_reversed():
    assert ReplaySelection("synthetic", 5, 5).start_frame == 5
    with pytest.raises(ValueError):
        ReplaySelection("synthetic", 5, 4)


def test_selection_and_fingerprint_are_immutable_and_repr_is_safe():
    f = fingerprint()
    selection = ReplaySelection("private-label")
    with pytest.raises(FrozenInstanceError):
        f.digest = "0"*64
    with pytest.raises(FrozenInstanceError):
        selection.interface = "changed"
    assert f.digest not in repr(f)
    assert selection.interface not in repr(selection)
    assert f.digest not in repr(create_replay_metadata("run", f, selection))


@pytest.mark.parametrize("f,s", [(None,ReplaySelection("synthetic")), (RecordingFingerprint("0"*64),None)])
def test_invalid_identity_inputs(f,s):
    with pytest.raises(ValueError):
        derive_replay_scope(f,s)
