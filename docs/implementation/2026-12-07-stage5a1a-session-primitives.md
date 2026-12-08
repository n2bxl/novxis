# Stage 5A.1a — Evidence Session primitives

**Status:** Proposed implementation, local acceptance pending.

This additive slice introduces immutable configuration and typed acquisition
outcomes in `novxis.session`, plus fixed diagnostic descriptors. It does
not yet implement an EvidenceSession runtime, read a PCAP, calculate time
or identities, enforce retention, or change any existing capture, parser,
state, graph, CLI or UI behavior.

| Value | Role |
| --- | --- |
| SourceKind / SourceDescriptor | Live/replay classification and caller-supplied opaque local source ID. |
| ObservationScope | Caller-supplied scope ID, source ID, interface label. |
| SessionMetadata | Independent runtime ID, source, scope and requested retention. |
| SessionStatus / StopReason / AcquisitionOutcome | Lifecycle vocabulary and consistent terminal acquisition classification, separate from closure. |
| RetentionPolicy | Requested positive evidence-count budgets; defaults mirror current receiver. |
| SessionDiagnostic | Fixed code, component, severity, continuation classification, message and remediation. |

Frozen slotted dataclasses and typed enums enforce basic value invariants.
Identifiers use a constrained opaque token syntax; no path or fingerprint
generation occurs. Scope must refer to the same source as metadata.
Labels and IDs are hidden from default repr but this is not a privacy
boundary or a safe export format. No serialization/IPC is introduced.
Runtime ID uniqueness, canonical source/scope IDs, interface identity and
segment selectors are deferred to 5A.1b and later source integration.

Requested retention limits are validated but not applied; complete byte,
history, transport and queue budgets are later design work. Normal count/time
completion does not mean complete evidence or lossless acquisition. The
diagnostic vocabulary is provisional; no exception is swallowed or classified
by these data types, and no recovery is promised.

The strict initial replay policy and later bounded ordering adapter remain
separate from these primitives. See [Stage 5A.0 review PR #71](https://github.com/n2bxl/novxis/pull/71)
for the architecture contract and observed timestamp regressions. No actual
recordings or private identifiers are needed for the unit tests.

## Acceptance

Run from the NOVXIS checkout with its existing Python 3.14 environment:

```sh
python -m pytest -q tests/session/test_primitives.py
python -m pytest -q
```

Verify focused input-validation, value immutability, scope isolation at the
configuration level, terminal reason/status mapping, and safe diagnostic
descriptor tests. These do not prove runtime session isolation or replay
determinism. The full suite must remain green; do not mark accepted until
the local results are recorded. Next checkpoint: 5A.1b, clock and identity.
