"""Stage 5A.1a: immutable values and validation; no capture dependency."""

from dataclasses import FrozenInstanceError, replace

import pytest

from novxis.session import (
    AcquisitionOutcome,
    DiagnosticCode,
    DiagnosticSeverity,
    ObservationScope,
    RetentionPolicy,
    SessionDiagnostic,
    SessionMetadata,
    SessionStatus,
    SourceDescriptor,
    SourceKind,
    StopReason,
)


def metadata():
    return SessionMetadata(
        session_id="run-1",
        source=SourceDescriptor(SourceKind.REPLAY, "source-a"),
        scope=ObservationScope("scope-a", "source-a", "recorded-interface"),
    )


def test_metadata_composes_independent_identities():
    first = metadata()
    second = replace(first, session_id="run-2")
    assert first != second
    assert first.scope == second.scope
    assert first.source == second.source
    assert first.retention == RetentionPolicy()


def test_distinct_scopes_can_share_source_and_interface():
    first = metadata()
    second = replace(first, scope=replace(first.scope, scope_id="scope-b"))
    assert first.scope != second.scope
    assert first.scope.interface == second.scope.interface


def test_live_metadata_is_valid_without_opening_a_source():
    source = SourceDescriptor(SourceKind.LIVE, "live-source")
    scope = ObservationScope("scope-live", source.source_id, "en-test")
    value = SessionMetadata("live-run", source, scope)
    assert value.source.kind is SourceKind.LIVE


@pytest.mark.parametrize("bad", ["", " ", "a/b", "a\nb", "a"*129, None, 123, True])
@pytest.mark.parametrize("field", ["session_id", "source_id", "scope_id"])
def test_invalid_identifiers(field, bad):
    value = metadata()
    with pytest.raises(ValueError):
        if field == "session_id":
            replace(value, session_id=bad)
        elif field == "source_id":
            replace(value.source, source_id=bad)
        else:
            replace(value.scope, scope_id=bad)


@pytest.mark.parametrize("bad", ["", " ", " label", "label ", "a\nb", "a"*129, None, 123])
def test_invalid_interface_labels(bad):
    with pytest.raises(ValueError):
        replace(metadata().scope, interface=bad)


def test_source_and_scope_must_match():
    with pytest.raises(ValueError, match="scope must belong"):
        replace(metadata(), scope=ObservationScope("other", "source-b", "interface"))


@pytest.mark.parametrize("field", ["source", "scope", "retention"])
def test_metadata_rejects_wrong_component_type(field):
    with pytest.raises(ValueError):
        replace(metadata(), **{field: {}})


def test_source_kind_requires_typed_enum():
    with pytest.raises(ValueError):
        SourceDescriptor("replay", "source")


@pytest.mark.parametrize("field", [
    "max_arp_bindings", "max_ndp_claims", "max_ndp_unlinked", "max_mdns_instances",
])
@pytest.mark.parametrize("bad", [0, -1, 1.5, True, "8", None])
def test_retention_rejects_nonpositive_or_noninteger_limits(field, bad):
    with pytest.raises(ValueError):
        RetentionPolicy(**{field: bad})


def test_retention_defaults_and_explicit_positive_policy():
    assert RetentionPolicy() == RetentionPolicy(256, 128, 128, 128)
    assert RetentionPolicy(1, 2, 3, 4).max_mdns_instances == 4


def test_configuration_values_are_frozen():
    value = metadata()
    for obj, name, replacement in (
        (value, "session_id", "changed"),
        (value.source, "source_id", "changed"),
        (value.scope, "scope_id", "changed"),
        (value.retention, "max_arp_bindings", 8),
    ):
        with pytest.raises(FrozenInstanceError):
            setattr(obj, name, replacement)


def test_identity_labels_not_in_default_metadata_repr():
    value = metadata()
    rendered = repr(value)
    for label in ("run-1", "source-a", "scope-a", "recorded-interface"):
        assert label not in rendered


@pytest.mark.parametrize(("reason", "status"), [
    (StopReason.END_OF_SOURCE, SessionStatus.COMPLETED),
    (StopReason.COUNT_LIMIT, SessionStatus.COMPLETED),
    (StopReason.TIME_LIMIT, SessionStatus.COMPLETED),
    (StopReason.USER_REQUEST, SessionStatus.STOPPED),
    (StopReason.SOURCE_ERROR, SessionStatus.FAILED),
    (StopReason.STATE_ERROR, SessionStatus.FAILED),
    (StopReason.POLICY_ERROR, SessionStatus.FAILED),
])
def test_acquisition_outcome_status(reason, status):
    outcome = AcquisitionOutcome(reason)
    assert outcome.reason is reason
    assert outcome.status is status
    with pytest.raises(FrozenInstanceError):
        outcome.reason = StopReason.USER_REQUEST


def test_outcome_rejects_untyped_reason():
    with pytest.raises(ValueError):
        AcquisitionOutcome("end_of_source")


def test_session_status_vocabulary():
    assert {status.value for status in SessionStatus} == {
        "initialized", "starting", "ingesting", "completed",
        "stopped", "failed", "closed",
    }


@pytest.mark.parametrize("code", list(DiagnosticCode))
def test_all_diagnostics_have_fixed_actionable_descriptions(code):
    diagnostic = SessionDiagnostic(code)
    assert diagnostic.component
    assert diagnostic.message
    assert diagnostic.suggested_action
    assert diagnostic.code.value.startswith("NVX-")
    assert isinstance(diagnostic.severity, DiagnosticSeverity)
    assert type(diagnostic.may_continue) is bool


@pytest.mark.parametrize("code", [
    DiagnosticCode.MALFORMED_FRAME, DiagnosticCode.RETENTION_OMISSION,
])
def test_recoverable_conditions_are_warnings(code):
    diagnostic = SessionDiagnostic(code)
    assert diagnostic.severity is DiagnosticSeverity.WARNING
    assert diagnostic.may_continue


@pytest.mark.parametrize("code", [
    DiagnosticCode.INVALID_OPERATION, DiagnosticCode.SOURCE_OPEN_FAILED,
    DiagnosticCode.SCOPE_MISMATCH, DiagnosticCode.STATE_FAILURE,
    DiagnosticCode.TIMESTAMP_REGRESSION,
])
def test_error_conditions_do_not_promise_continuation(code):
    diagnostic = SessionDiagnostic(code)
    assert diagnostic.severity is DiagnosticSeverity.ERROR
    assert not diagnostic.may_continue


def test_diagnostic_rejects_arbitrary_codes_and_is_frozen():
    with pytest.raises(ValueError):
        SessionDiagnostic("private path or exception")
    diagnostic = SessionDiagnostic(DiagnosticCode.SOURCE_OPEN_FAILED)
    with pytest.raises(FrozenInstanceError):
        diagnostic.code = DiagnosticCode.STATE_FAILURE
