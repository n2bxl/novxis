"""Pure replay time bounds and an independent monotonic runtime clock."""

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Context, Decimal, Inexact, InvalidOperation, Overflow, MAX_EMAX, MIN_EMIN
from time import monotonic_ns

from novxis.session.diagnostics import DiagnosticCode, SessionDiagnostic


_ZERO = Decimal(0)
# Explicit arithmetic resource limit, not a capture timestamp resolution.
_MAX_EVALUATION_DIGITS = 1024


def _finite_decimal(value: Decimal, name: str) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")


class TimestampRegressionError(ValueError):
    """A strict replay ordering violation; no timestamp has been committed."""

    @property
    def diagnostic(self) -> SessionDiagnostic:
        return SessionDiagnostic(DiagnosticCode.TIMESTAMP_REGRESSION)


@dataclass(frozen=True, slots=True)
class ReplayClock:
    """Immutable bounds of accepted frames, in original observation time.

    Prepare the next value before applying a frame; publish it only after
    successful processing. Equal timestamps are valid. No wall-clock time
    or reordering is used. Negative finite timestamps are representable.
    """

    first_timestamp: Decimal | None = None
    last_timestamp: Decimal | None = None

    def __post_init__(self) -> None:
        if self.first_timestamp is None and self.last_timestamp is None:
            return
        _finite_decimal(self.first_timestamp, "first_timestamp")
        _finite_decimal(self.last_timestamp, "last_timestamp")
        if self.first_timestamp > self.last_timestamp:
            raise ValueError("first_timestamp must not exceed last_timestamp")

    def advance(self, timestamp: Decimal) -> "ReplayClock":
        """Return candidate bounds without changing the current clock."""
        _finite_decimal(timestamp, "timestamp")
        if self.last_timestamp is None:
            return ReplayClock(timestamp, timestamp)
        if timestamp < self.last_timestamp:
            raise TimestampRegressionError("Replay timestamp regressed in strict file order.")
        return ReplayClock(self.first_timestamp, timestamp)

    def as_of(self, after_seconds: Decimal = _ZERO) -> Decimal | None:
        """Evaluate at final accepted time plus a nonnegative exact offset.

        Empty replay has no time reference. The calculation is independent
        of the caller's Decimal context and never mutates capture bounds.
        """
        _finite_decimal(after_seconds, "after_seconds")
        if after_seconds < _ZERO:
            raise ValueError("after_seconds must be nonnegative")
        if after_seconds == _ZERO:
            return self.last_timestamp
        if self.last_timestamp is None:
            raise ValueError("Cannot offset an empty replay")
        if self.last_timestamp == _ZERO:
            return after_seconds

        # Align both coefficients exactly, with room for a carry. Bound
        # pathological exponent gaps before constructing a large coefficient.
        left = self.last_timestamp
        precision = max(left.adjusted(), after_seconds.adjusted()) - min(
            left.as_tuple().exponent, after_seconds.as_tuple().exponent
        ) + 2
        if precision > _MAX_EVALUATION_DIGITS:
            raise ValueError("Replay evaluation exceeds supported arithmetic precision")
        context = Context(
            prec=precision, Emin=MIN_EMIN, Emax=MAX_EMAX,
            traps=[Inexact, InvalidOperation, Overflow],
        )
        try:
            return context.add(left, after_seconds)
        except (Inexact, InvalidOperation, Overflow):
            raise ValueError("Replay evaluation cannot be represented exactly") from None


@dataclass(frozen=True, slots=True)
class RuntimeClock:
    """Independent monotonic nanoseconds for future runtime measurements."""

    reader: Callable[[], int] = field(default=monotonic_ns, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not callable(self.reader):
            raise ValueError("runtime clock reader must be callable")

    def now_ns(self) -> int:
        value = self.reader()
        if type(value) is not int or value < 0:
            raise ValueError("runtime clock must return nonnegative integer nanoseconds")
        return value
