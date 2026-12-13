# Stage 5A.1c — Synchronous Evidence Session orchestration

**Status:** Developer-reported local acceptance passed; review/merge pending.
Base: 4f11d60, developer-reported post-merge 1,210 passing tests (5.33 s).
Parent: [ADR 0004](../architecture/0004-evidence-session-contract.md).

## Scope and provisional decisions

EvidenceSession is a one-shot replay-only facade. Source and processor
factories receive immutable SessionMetadata and must construct fresh,
independent adapters without external host-context queries. A factory that
raises before returning a source must release its own partial resources.
Source open/read receive a cooperative cancellation token; read returns a
CapturedFrame or None for EOF or cooperative cancellation. Source report supplies known loss or None.
The source is closed after every attempted acquisition, including a partially
failed open. The source adapter must make close safe to retry.

Application calls are serialized on one owner/worker. Only CancellationToken
is cross-thread safe; no asynchronous executor, thread pool, capture queue,
or lock around external calls. A source may check the token while blocked;
cancellation cannot forcibly interrupt a noncooperative adapter. Stop is legal
during Starting/Ingesting; a pre-requested token stops before source creation.
An active close requests stop and defers Closed until start finishes cleanup;
it returns immediately, not a synchronous join. Close before start invokes
no factory; close after terminal acquisition is idempotent once successful.
If cleanup fails, remain Failed and allow explicit close retry; no claim
of resource release on adapter failure. An original failure reason is
preserved if report or cleanup also fails, with additional diagnostic codes.
No new start after terminal/closed.

Processor owns mutable protocol state and returns APPLIED, clean REJECTED
(malformed frame) or clean UNSUPPORTED (unsupported frame); the latter two
must leave evidence unchanged. Validate interface label and strict timestamp order before
apply. Commit accepted bounds only after APPLIED; a separate ordering bound
includes clean rejections so a later older frame cannot slip through.
A cancellation request during apply takes effect at the next boundary.
A request during read can leave a fetched frame unapplied; report stopped,
not EOF. Label comparison is a contract check, not proof of recorded interface
identity; actual source selection and verification are later adapter gates.

Expected adapter exceptions fail visibly, with fixed diagnostic descriptors
and no exported raw exception text. Source/ordering failures can retain
consistent partial evidence; uncertain processor mutation blocks snapshots.
Process-control exceptions propagate after cleanup attempts; no guarantee
of recovery from process termination or OOM. Report/close failure can turn
normal completion/stop into source failure. Diagnostic descriptors are
deduplicated by code; clean rejection count is separate. Acquisition
diagnostics remain accessible even if the evidence view is unsafe.

Snapshot queries are allowed only after acquisition terminates and before
Closed, and only when state is known consistent. Projection is delegated
at the explicit immutable clock evaluation time, not a state mutation.
Projection failure raises a safe diagnostic and may be retried under the
processor read-only contract. Snapshot contains immutable metadata, bounds,
as-of, outcome, counts, known source loss, diagnostics and a minimal
ProcessorView. The tuple-of-string-descriptors view is a deliberately narrow
synthetic contract, NOT a production graph schema or permission to export
raw packet/private contents. A future adapter must provide deeply immutable
typed real evidence and enforce bounded retention. Semantic equality uses
semantic_key() excluding runtime session ID but retaining scope, source,
policy, time, outcome and omissions. No arbitrary seek.

The incomplete indicator is conservative: abnormal termination, rejection,
unknown/nonzero source loss or retention omission. False means none of these
indicators was reported, not complete network visibility. No loss accounting
for live transport or capture, no retention enforcement, no source count or
time limits implemented here. Snapshot failure does not imply full replay
or graph parity. Real PCAP adapter, bounded timestamp ordering, protocol
integration and production graph views remain deferred.

## Acceptance

Synthetic test doubles exercise lifecycle, ordered processing, pre-/mid-run
cancellation, deferred close, failed cleanup retry, source and state failures,
strict order across rejected frames, consistent partial views, repeatable
queries, omission indicators and session isolation. No private capture
material, raw source digests or OS commands needed.

```sh
python -m pytest tests/session/test_orchestration.py -q
python -m pytest tests/session -q
python -m pytest -q
```

Local M5 focused and complete regression acceptance required before squash
merge into the architecture branch. No tests independently executed in the
assistant environment. Stage 5A.1d will close out the headless synthetic
contract before shared protocol-processing integration.

### Local acceptance results — 2026-12-13

Developer-reported on the M5 macOS development environment (Python 3.14.6,
pytest 9.1.1), Stage 5A.1c feature checkout (implementation head at
review: 96594bb):

- Focused orchestration: **48 passed in 0.05s**.
- Complete session suite: **224 passed in 0.06s**.
- Full regression: **1,265 passed in 5.35s**, no reported failures or
  skips (1,210 baseline plus 48 orchestration and seven additional
  parametrized diagnostic cases).

These results are user-reported, not independently executed by the assistant.
This documentation update changes no executable code or tests.
Squash merge into the desktop architecture branch, not main, after review;
repeat the full regression on the merged branch before 5A.1d.
Synthetic acceptance does not establish real capture/replay or graph parity.
