"""Small, fixed diagnostic vocabulary for session primitives.

Codes are provisional until the diagnostic contract is accepted. Fixed
messages avoid embedding raw paths, identifiers, payloads or exception text.
"""

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import NamedTuple


class DiagnosticSeverity(StrEnum):
    WARNING = "warning"
    ERROR = "error"


class DiagnosticCode(StrEnum):
    INVALID_OPERATION = "NVX-SES-001"
    SOURCE_OPEN_FAILED = "NVX-CAP-001"
    MALFORMED_FRAME = "NVX-DEC-001"
    SCOPE_MISMATCH = "NVX-SCP-001"
    STATE_FAILURE = "NVX-STA-001"
    TIMESTAMP_REGRESSION = "NVX-CLK-001"
    RETENTION_OMISSION = "NVX-RES-001"


class _DiagnosticSpec(NamedTuple):
    component: str
    severity: DiagnosticSeverity
    may_continue: bool
    message: str
    suggested_action: str


_SPECS = MappingProxyType({
    DiagnosticCode.INVALID_OPERATION: _DiagnosticSpec(
        "session", DiagnosticSeverity.ERROR, False,
        "The operation is not valid for the current session state.",
        "Check the session lifecycle before retrying the operation.",
    ),
    DiagnosticCode.SOURCE_OPEN_FAILED: _DiagnosticSpec(
        "source", DiagnosticSeverity.ERROR, False,
        "The selected source could not be opened.",
        "Check source availability and read permissions.",
    ),
    DiagnosticCode.MALFORMED_FRAME: _DiagnosticSpec(
        "decoder", DiagnosticSeverity.WARNING, True,
        "A malformed frame was rejected without changing evidence state.",
        "Inspect the source locally if this warning recurs.",
    ),
    DiagnosticCode.SCOPE_MISMATCH: _DiagnosticSpec(
        "scope", DiagnosticSeverity.ERROR, False,
        "The observation does not belong to the declared scope.",
        "Select the correct recording or observation scope.",
    ),
    DiagnosticCode.STATE_FAILURE: _DiagnosticSpec(
        "state", DiagnosticSeverity.ERROR, False,
        "Evidence processing could not guarantee consistent state.",
        "Stop processing and inspect the local diagnostic details.",
    ),
    DiagnosticCode.TIMESTAMP_REGRESSION: _DiagnosticSpec(
        "clock", DiagnosticSeverity.ERROR, False,
        "A timestamp violates the selected strict replay ordering policy.",
        "Review the recording's timestamps and supported ordering options.",
    ),
    DiagnosticCode.RETENTION_OMISSION: _DiagnosticSpec(
        "resources", DiagnosticSeverity.WARNING, True,
        "Evidence was omitted under a retention limit.",
        "Review evidence limits and incomplete-result indicators.",
    ),
})


@dataclass(frozen=True, slots=True)
class SessionDiagnostic:
    """Safe diagnostic descriptor, not an exception or a recovery engine.

    may_continue describes the classified condition, not a guarantee of
    recovery. In particular, MALFORMED_FRAME applies only to rejection that
    leaves state consistent. The caller must establish that condition.
    """

    code: DiagnosticCode

    def __post_init__(self) -> None:
        if not isinstance(self.code, DiagnosticCode):
            raise ValueError("code must be a DiagnosticCode")

    @property
    def component(self) -> str:
        return _SPECS[self.code].component

    @property
    def severity(self) -> DiagnosticSeverity:
        return _SPECS[self.code].severity

    @property
    def may_continue(self) -> bool:
        return _SPECS[self.code].may_continue

    @property
    def message(self) -> str:
        return _SPECS[self.code].message

    @property
    def suggested_action(self) -> str:
        return _SPECS[self.code].suggested_action
