"""Strict replay ordering and exact, non-destructive time evaluation."""

from dataclasses import FrozenInstanceError
from decimal import Decimal, localcontext

import pytest

from novxis.session.clock import ReplayClock, RuntimeClock, TimestampRegressionError
from novxis.session.diagnostics import DiagnosticCode


D = Decimal


def test_empty_clock_has_no_fabricated_time():
    clock = ReplayClock()
    assert clock.first_timestamp is clock.last_timestamp is clock.as_of() is None
    assert clock.as_of(D("-0")) is None
    with pytest.raises(ValueError, match="empty"):
        clock.as_of(D("0.1"))


def test_advance_is_immutable_and_accepts_equal_timestamps():
    original = ReplayClock()
    first = original.advance(D("1700000000.000000001"))
    equal = first.advance(D("1700000000.0000000010"))
    later = equal.advance(D("1700000000.000000002"))
    assert original.as_of() is None
    assert first.first_timestamp == first.last_timestamp
    assert equal == first
    assert later.first_timestamp == first.first_timestamp
    assert later.last_timestamp == D("1700000000.000000002")
    with pytest.raises(FrozenInstanceError):
        later.last_timestamp = D(0)


def test_regression_does_not_change_accepted_bounds():
    clock = ReplayClock().advance(D("1.20")).advance(D("1.30"))
    with pytest.raises(TimestampRegressionError) as exc:
        clock.advance(D("1.299999999"))
    assert exc.value.diagnostic.code is DiagnosticCode.TIMESTAMP_REGRESSION
    assert not exc.value.diagnostic.may_continue
    assert clock.first_timestamp == D("1.20")
    assert clock.as_of() == D("1.30")


@pytest.mark.parametrize("bad", [None, True, 1, 1.0, "1", D("NaN"), D("sNaN"), D("Infinity"), D("-Infinity")])
def test_reject_invalid_timestamp(bad):
    with pytest.raises(ValueError):
        ReplayClock().advance(bad)


@pytest.mark.parametrize("bad", [None, True, 1, 1.0, "1", D("NaN"), D("sNaN"), D("Infinity"), D("-Infinity"), D("-0.001")])
def test_reject_invalid_offset(bad):
    with pytest.raises(ValueError):
        ReplayClock().advance(D(1)).as_of(bad)


@pytest.mark.parametrize("first,last", [(None,D(1)), (D(1),None), (D(2),D(1)), (D("NaN"),D(1)), (1,D(1))])
def test_reject_inconsistent_bounds(first, last):
    with pytest.raises(ValueError):
        ReplayClock(first,last)


def test_query_is_exact_repeatable_and_context_independent():
    clock = ReplayClock().advance(D("1700000000.123456789012345678901234567890"))
    before = clock.as_of()
    with localcontext() as context:
        context.prec = 5
        context.Emax = 9
        context.Emin = -9
        assert clock.as_of(D("120.000000000000000000000000000001")) == D(
            "1700000120.123456789012345678901234567891"
        )
        assert clock.as_of() == before
    assert clock.last_timestamp == before


def test_negative_observation_time_is_not_rewritten():
    clock = ReplayClock().advance(D("-2.5"))
    assert clock.as_of() == D("-2.5")
    assert clock.as_of(D("2.5")) == D(0)


def test_zero_timestamp_is_not_empty():
    clock = ReplayClock().advance(D(0))
    assert clock.as_of() == D(0)
    assert clock.as_of(D("1.1")) == D("1.1")


def test_pathological_precision_fails_without_mutating_bounds():
    clock = ReplayClock().advance(D("1e10000"))
    with pytest.raises(ValueError, match="precision"):
        clock.as_of(D(1))
    assert clock.as_of() == D("1e10000")


def test_independent_injected_runtime_clock():
    readings = iter([100, 300, 600])
    runtime = RuntimeClock(lambda: next(readings))
    replay = ReplayClock().advance(D("10.123"))
    assert runtime.now_ns() == 100
    assert replay.as_of(D(120)) == D("130.123")
    assert runtime.now_ns() == 300
    assert replay.as_of() == D("10.123")
    assert runtime.now_ns() == 600


@pytest.mark.parametrize("bad", [None, True, -1, 0.5, "1"])
def test_invalid_runtime_reading(bad):
    with pytest.raises(ValueError):
        RuntimeClock(lambda: bad).now_ns()


def test_runtime_reader_must_be_callable():
    with pytest.raises(ValueError):
        RuntimeClock(None)
