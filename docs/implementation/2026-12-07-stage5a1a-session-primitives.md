# Stage 5A.1a — Evidence Session primitives

**Status:** Developer-reported local acceptance passed; PR review/merge pending.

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
determinism. The full suite must remain green. Next checkpoint: 5A.1b, clock and identity.

### Local acceptance results

Developer-reported on the M5 macOS development environment (December 7 local time):

- Focused session suite: **91 passed in 0.03s**.
- Initial full suite: 1,123 passed, 9 failed in 5.58s. All nine failures were optional branding raster tests failing to import CairoSVG because its native Cairo library could not be located; no raster assertions were reached.
- After setting the integrated terminal's native library search path, CairoSVG 2.9.1 imported successfully. Failed-test rerun: **9 passed in 0.14s**.
- Final full regression: **1,132 passed in 5.27s**, no failures or skips (previous baseline 1,041 plus 91 new tests).

For a Homebrew Cairo installation on macOS, the developer used the following shell-local environment adjustment:

```sh
export DYLD_FALLBACK_LIBRARY_PATH="$(brew --prefix cairo)/lib${DYLD_FALLBACK_LIBRARY_PATH:+:$DYLD_FALLBACK_LIBRARY_PATH}"
python -c "import cairosvg; print(cairosvg.__version__)"
python -m pytest --lf -q
python -m pytest -q
```

No code change was needed to resolve the environment failure. Optional native dependency handling and persistent developer environment documentation can be considered separately. Results are user-reported, not independently rerun by the assistant. No runtime session or replay acceptance is implied.
