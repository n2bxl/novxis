# Stage 5A.1b — Replay clock and semantic identity

**Status:** Developer-reported local acceptance passed; review/merge pending.
Parent contract: [ADR 0004](../architecture/0004-evidence-session-contract.md).
Base: merged Stage 5A.1a (58c78f8), reported 1,132 passing tests.

## Clock contract

- ReplayClock is an immutable pair of accepted observation bounds. Empty means
  both absent, not epoch or wall time. Finite Decimal timestamps (including
  signed pre-epoch values) are preserved; equal timestamps are allowed.
- advance(timestamp) returns candidate bounds. A decrease raises
  TimestampRegressionError with the existing NVX-CLK-001 descriptor before
  any frame application. The next session orchestrator must publish the
  candidate only after a successful processing boundary and mark incomplete
  failures explicitly. No clock here runs acquisition or mutates evidence.
- as_of(after_seconds=Decimal(0)) is a pure query; finite nonnegative Decimal
  offsets only. Zero offset on empty returns None; nonzero offset is invalid.
  Exact addition uses an independent Decimal context with sufficient precision;
  pathological coefficient alignment beyond 1,024 digits is rejected rather
  than rounded. This is a proposed arithmetic guard, not a packet resolution
  limit. Existing provider timestamp conversion is unchanged.
- RuntimeClock exposes injectable monotonic integer nanoseconds, independent
  of observation/evaluation time. No elapsed scheduling or cancellation yet.
- No reordering, arbitrary seek, TTL mutation or replay-provider changes.

## Scope key version 1

RecordingFingerprint is lowercase hex SHA-256 of complete recording bytes.
fingerprint_recording hashes immutable bytes chunks in order, with no path,
network or host queries. Chunk boundaries are irrelevant. Caller must ensure
the byte stream is complete and immutable and that replay reads identical bytes;
source opening, actual digest verification and selection enforcement belong
to the later real-source adapter. A digest alone is not proof of authenticity.

ReplaySelection declares one interface and half-open global source-frame range
[start, stop), with zero-based unsigned 64-bit ordinals, None stop for EOF,
and equal bounds for an empty selection. Ranges refer to original stored
frame order, not chronological reordering or per-interface ordinal.
An explicit recorded (section, interface) pair, when supported, identifies the
interface; the display label then does not affect the scope key. Otherwise the
exact printable label is a declared selector, not verified interface identity.
Known mixed inputs must be rejected or explicitly selected by the future adapter;
these types do not enforce membership or prove network continuity.

Canonical bytes: ASCII JSON array, ensure_ascii=True, separators=(",",":"),
no whitespace, exact string labels (no normalization), field order
[digest, interface_selector, start_frame, stop_frame]. Selector is
["declared", label] or ["recorded", section, interface]. None encodes as null.
Hash input is ASCII domain novxis:replay-scope:v1 followed by one NUL byte
and the canonical bytes. Source ID is sha256:<digest>, scope ID is
replay-v1:<sha256 hex>. Different explicit ranges (including EOF versus a
numeric stop) remain distinct even when they happen to contain the same frames.

The key relies on SHA-256 collision resistance, not guaranteed uniqueness.
Do not use a known conflicting digest/key as identity; future persistence
must fail closed on detected conflicting canonical preimages and retain
local provenance. No registry or collision detection is implemented here.
No private fingerprints, scope IDs, labels or recordings should be published.
These are local identifiers, not anonymization or a public tracking mechanism.

create_replay_metadata composes existing types; runtime ID uniqueness remains
the caller's responsibility. Runtime ID, retention policy, evaluation time,
path and display-only indexed interface label do not enter the key.
Retention and projection policy still belong to reproducibility inputs.
Existing caller-supplied metadata APIs remain compatible.

## Acceptance

Run from the feature branch with the documented development environment:

```sh
python -m pytest tests/session/test_clock.py tests/session/test_identity.py -q
python -m pytest tests/session -q
python -m pytest -q
```

Tests cover synthetic timestamp bounds, strict ordering, exact repeatable
queries, empty behavior, independent runtime readings, canonical scope
encoding, chunk-invariant hashes, isolation and invalid inputs. No new
dependency or protocol/CLI/UI change. No real replay or graph parity claim.
The bounded ordering adapter, source selection/verification, lifecycle,
processor, snapshot orchestration and failure accounting remain deferred.
Local M5 execution and full regression acceptance are required before merge.

### Local acceptance results — 2026-12-13

Developer-reported on the M5 macOS environment (Python 3.14.6,
pytest 9.1.1), on the Stage 5A.1b implementation checkout
(remote implementation head at review: 4430f08), after setting the
documented Cairo library search path:

- Focused clock and identity suite: **78 passed in 0.05s** (38 clock,
  40 identity).
- Complete session suite: **169 passed in 0.06s**.
- Full regression suite: **1,210 passed in 5.34s**, no reported failures
  or skips (1,132 baseline plus 78 new cases).

These are developer-reported results, not independently executed by the
assistant. This documentation update changes no executable code or tests.
Squash merge into the desktop architecture branch, not main, after review.
Repeat the full regression on the merged branch before starting 5A.1c.
Actual replay-source verification, lifecycle and protocol/graph parity
remain separate acceptance gates.
