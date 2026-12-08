# ADR 0004 (proposal): Evidence Session and deterministic offline replay

- **Date:** 2026-11-30
- **Status:** Proposed implementation-facing Stage 5A.0 contract; agreed direction, detailed policies subject to review and tests. Not implemented.
- **Parent:** [ADR 0003 — desktop product pivot](0003-desktop-product-pivot-proposal.md)
- **Related:** [Permanent 2D reference](0001-permanent-2d-reference-and-shared-graph.md), [evidence-first address relationships](0002-evidence-first-address-relationships.md)

## 1. Intent and boundaries

Refactor, do not reinvent: recorded and live frames should use the same authoritative protocol interpretation and scoped graph semantics. Offline replay is a permanent product capability as well as the reproducible evidence laboratory. Stage 5A supports existing ARP, option-backed NDP and mDNS/DNS-SD evidence; preserve the Stage 4 reference view, existing CLI behavior and privilege boundaries. Build the engine before the controls.

The user favors Hexagonal Architecture (ports and adapters), delegated processing, isolated sessions, a single logical writer, immutable snapshot queries, simple headless sequential replay and staged tests. Apply patterns to actual boundaries, not one abstraction per pattern. No desktop host selection, new protocol coverage, full UI redesign, arbitrary seek, continuous monitoring, concurrent capture queue, multi-scope session orchestration, cross-network entity resolution, active investigation or 3D/Cinematic Mode implementation in this stage.

## 2. Logical architecture and ownership

```text
Application / CLI / future desktop host
             |
       EvidenceSession (facade)
        /     |       \
 Source port  Clock   Scope + policy
        |
 CapturedFrame -> EvidenceProcessor -> protocol pipelines
                        |
                 scoped evidence state
                        |
          consistent read-only evidence view
                        |
               typed graph projection
                        |
               immutable snapshot
                        |
        2D / CLI / tests / future renderers
```

These are logical responsibilities, not mandatory class/module names or a single process layout.

| Component | Responsibility |
| --- | --- |
| Application | Own independent session lifetimes; execute blocking work outside UI event loop. |
| EvidenceSession | Coordinate source, scope, policy, lifecycle, clock and processing; expose a small public API. |
| EvidenceSource | Acquire/emit CapturedFrame records, report stop reason and known loss, close source. |
| SessionClock | Define observation/evaluation/runtime time policies; no wall-clock fallback for replay. |
| ObservationScope | Explicit association boundary and semantic scope identity. |
| EvidenceProcessor | Dispatch to supported pipelines and coordinate mutations; session does not contain per-protocol branches. |
| Protocol pipelines / scoped state | Decode and correlate evidence, own bounded private mutable records and retention. |
| Graph projection | Derive typed evidence relationships without acquisition, mutation or rendering. |
| Snapshot | Immutable, consistent evidence/graph view with provenance, omissions, revision and as-of. |

Dependency injection supplies source, clock and processor/test doubles. The core does not import UI/desktop frameworks or invoke OS tools for replay. Ports are local Python contracts initially, not necessarily HTTP APIs. Adapters preserve the existing narrow privileged capture producer and validated bounded transport: do not move raw frames or arbitrary TXT/payloads into an unprivileged renderer. A single logical evidence authority is not a requirement for a single OS process or for eliminating the current bounded producer/receiver distinction.

## 3. Mutable-state and execution contract

One logical mutation authority per scoped store. The processor coordinates ordered writes; protocol-specific state remains owned by its corresponding pipeline. No renderer or external consumer receives mutable references to live state. Separate sessions never share mutable protocol state, even when replaying the same recording.

Initial headless replay runs synchronously and in file order on the calling worker; no thread pool, asynchronous framework or frame queue is required in 5A.1. The application can later run blocking acquisition off its UI thread. Capture and investigation are independent: passive snapshot inspection never sends packets; future active investigation requires separate explicit authorization and scoped evidence intake.

Obtain a consistent read view at one mutation boundary and one evaluation timestamp. Snapshot construction must not observe half-applied updates. Release state locks before expensive rendering, external I/O or callbacks; any projection outside the mutation boundary must consume a consistent immutable copy. A frozen dataclass containing mutable nested lists/dicts is not sufficient. Distinguish evidence revision from time-dependent projection/freshness and runtime-only metadata. Equality of semantic snapshots excludes run-specific counters/timing/UUIDs but includes relevant provenance, scoped IDs, policy, omission indicators and freshness.

Future producer-consumer execution may use a bounded queue and ordered state application even if decoding becomes concurrent. Measure first. Offline readers can wait for processing, never silently skip due to speed; live traffic cannot be made to wait, so bounded buffering, explicit overload policy and known drop reporting are required. Distinguish acquisition loss, decode rejection, retention eviction, transport omission and deliberately coalesced/filtered render updates. Do not imply capture completeness when loss is unknown.

## 4. Public session API and lifecycle

Illustrative Python contract (not implemented; exact types/signatures and cancellation mechanics to be reviewed):

```python
session = create_replay_session(source=source, scope=scope, policy=policy)
try:
    session.start()  # synchronous headless replay in initial implementation
    baseline = session.snapshot()
    later = session.snapshot(after_seconds=Decimal("120"))
    repeated = session.snapshot()
    # baseline and repeated have equivalent semantic content
finally:
    session.close()
```

Commands change lifecycle; queries do not change retained evidence or a shared evaluation clock. Candidate operations: start, stop (cooperative request), snapshot, close. A replay-only evaluation parameter is distinct from runtime timing. A future playback controller may maintain a selected time without changing the recorded evidence. No mandatory HTTP API or GUI executor in the core.

| State | Meaning |
| --- | --- |
| Initialized | Source not started. |
| Starting | Validate selection/open source. |
| Ingesting | Apply supported observations. |
| Completed | Requested acquisition operation finished normally, with explicit reason and completeness. |
| Stopped | Intentional early termination. |
| Failed | Fatal acquisition or state error. |
| Closed | Resources released; no further ingestion. |

Proposed one-shot lifecycle: Initialized -> Starting -> Ingesting -> Completed/Stopped/Failed; early stop/failure at startup supported. Terminal acquisition states remain inspectable until Closed only if evidence is consistent; partial/failed output is clearly marked. Closing active acquisition requests stop and performs cleanup before marking closed; no orphaned source. Close is idempotent. Restart requires a new session. Start/stop/snapshot/close in illegal states, startup/cleanup failures and cooperative cancellation need explicit tests and finalized operation semantics in 5A.1. Do not assume that synchronous start allows same-thread stop; a cancellation token/test source or an external worker can supply the stop request. Do not expose partial state after a failed mutation that cannot be proven consistent.

## 5. Identity, scope and provenance

Separate runtime session ID (unique per execution), source fingerprint (immutable recording content, kept local for private sources), and semantic observation scope. A replay scope is an explicitly declared recording/interface/segment selection, not proof of physical network identity. Identical selection yields stable graph identities across runs; evaluation time is not part of a node or edge key. New scopes must not merge even when IPs, MACs, names or service instances coincide. A roaming device is separate scoped observations; future optional correlation preserves provenance and uncertainty rather than merging evidence.

Proposed key design for review in 5A.1b: a versioned, unambiguous canonical encoding of source content identity plus explicit interface/segment selector, hashed with domain separation. Prefer immutable frame-index boundaries to ambiguous timestamps; identify actual interface when supported, do not treat a fallback label as verified identity. Use a local-only fingerprint/derived key for private sources, not a public tracking identifier. Define encoding, versioning, input immutability and collision handling before implementation. No random runtime UUID or wall time in semantic key. Retention and protocol/projection configuration are part of reproducibility inputs; they need not change scope identity.

Stage 5A supports one explicit scope per replay run. Reject known unsupported multi-interface or mixed-network input unless pre-separated/explicit supported selection; unknown boundaries must not become claims of network continuity. PCAP may not contain enough interface metadata to detect every ambiguous capture. Future assisted segmentation may use DHCP, gateway/prefix/RA observations, time gaps and independently observed OS configuration, with confirmation/policy; none alone proves network identity.

## 6. Time and non-destructive snapshot evaluation

Observation time: original packet timestamp, represented with existing Decimal precision. Evaluation time: explicit as-of used to determine record freshness. Runtime time: elapsed performance, cancellation/timeouts and scheduling via a monotonic clock. Never conflate these.

Initial replay selection is processed to completion. Queries default to the final accepted frame timestamp, or that timestamp plus a nonnegative finite Decimal offset. Equivalent absolute as-of input may be considered when signatures are finalized; do not support competing parameters with ambiguous precedence. No query before the end of retained acquisition, no fabricated future traffic and no arbitrary historical seek. A valid empty selection yields empty evidence with capture bounds/as-of absent, not Unix epoch or today; offset on an empty reference must have explicit validation (propose reject nonzero offset). Partial output uses the actual accepted bounds and explicit incomplete status; never claim the full requested interval. Timestamp bounds, invalid input and partial-state handling must be tested.

Replay queries must be non-destructive: evaluate T+0, T+120, T+0 and compare first and third semantic outputs. Expiring one RR does not expire an entire service or prove a device offline. Do not prune records solely because a snapshot query is later. This is a retained-state evaluation, not full time-travel or recovery of evidence evicted during ingestion.

### Timestamp regression and explicit ordering policies

The local fixture check found one adjacent timestamp regression of 97.519 ms in an ARP-only portion of the address-baseline excerpt; five successive frames in the inspected excerpt were behind the preceding high-water mark. The original mixed-network recording had one adjacent regression of 189.875 ms in 218,581 intervals. These are developer-reported measurements, not a proof that the same incident produced both regressions or that all late observations fit a particular window. A negative adjacent delta is not the same as lateness relative to the maximum observed timestamp. Do not commit actual capture bytes, identifiers or paths.

Strict file-order validation remains the initial supported policy: equal timestamps are valid, decreasing timestamps fail before applying the offending frame, with explicit incomplete outcome; never silently skip, clamp or sort. This is not a universal requirement that valid captures must be monotonic. An explicit bounded offline ordering adapter is the proposed follow-up before real fixture acceptance. It sits between the replay provider and processor, retains original timestamps and source frame ordinal, and emits chronologically using a min-heap keyed by (timestamp, original ordinal). Track maximum observed time separately from the emission watermark. Stable ties preserve file order; EOF drains the heap in order. Define the boundary convention, late-beyond-window behavior, frame/byte caps, cleanup and omission reporting before implementing it. Fail visibly on a limit violation rather than silently discarding evidence. Preserve original files. Record ordering policy and statistics in replay provenance; the policy is part of reproducibility inputs, not proof of network identity.

A 250 ms lateness window is an experimental candidate, not an accepted default or a guarantee: measure maximum lateness against the running maximum and memory demands first. Bounded reordering is not a prerequisite for 5A.1a primitives. Add synthetic older-conflicting-ARP-after-newer tests before enabling the adapter; verify equal timestamps, exact boundaries, EOF drain and overload. Keep legacy CLI behavior and live ordering unchanged. No new live capture queue or whole-file sorting is required.

### Targeted source audit (pivot baseline ca558881274437953be79e3115a60dcb14a8e074)

- [PcapReplayProvider](../../novxis/capture/pcap_replay.py) iterates the file in stored order, preserves Decimal timestamps and closes its reader in finally. It does not currently impose a monotonic ordering check.
- [NetworkState.observe_arp](../../novxis/state/network.py) refreshes matching bindings using min/max timestamps, but a changed hardware claim replaces the current binding in processing order and resets timestamps/count. Older conflicting claims can therefore displace later ones if delivered out of order. This is a specific reason not to assume arbitrary ordering is safe.
- [NDP state](../../novxis/state/ndp.py) uses min/max timestamps and bounded retained claims/unlinked evidence; timestamp handling varies by operation.
- [mDNS service state](../../novxis/state/mdns_services.py) and [reconciliation](../../novxis/state/mdns_reconciliation.py) accept explicit as-of queries after latest observations; freshness views are constructed from retained records. This supports the query direction, not a proof that all composed adapters are non-destructive.
- [mDNS replay CLI](../../novxis/cli/mdns_state_replay.py) takes the maximum frame timestamp and currently falls back to Decimal(0) for empty input. The new unified session proposes absent capture time instead; preserve old CLI contract until deliberate review.
- [LiveARPGraphState](../../novxis/web/live_state.py) maintains a lock, random capture scope, receiver state and graph revision tracking. Audit projection/state side effects before reuse, and do not equate existing receiver revision changes with mutation of underlying protocol facts.

No tests were run for this audit, and no assumption is made that all source/decoder/state behavior has been examined.

## 7. Historical host context

Offline sessions do not invoke live OS-context collection, DNS lookups or network probes. Historical context unavailable unless separately recorded/observed, typed and scoped; a DHCP ACK is not a current OS route. Existing live context is one-time at session metadata. Future OS notifications plus periodic reconciliation (candidate 60 seconds), wake/interface changes and manual refresh can yield timestamped configuration-change evidence. Poll time is detection time, route changes alone do not prove scope changes. Monitoring and sidecar recording are deferred.

## 8. Diagnostics and recovery

The user wants actionable, component-specific errors inspired by IT troubleshooting workflows. Proposed structured diagnostic fields: stable code, component/operation, severity, recoverability, safe human-readable message and suggested action, session outcome, optional sanitized context and internal exception cause. Candidate families SES (lifecycle), CAP (source), DEC (decode), SCP (scope), STA (state), CLK (time), GRF (projection), UI (presentation), RES (resources); NVX prefix and exact numbering are provisional, not shipped codes. Future wiki reference can map code to likely causes and resolutions.

Expected malformed/unsupported frame -> typed rejection/diagnostic, count, continue only if state is consistent. Fatal source/state/contract error -> fail visibly, release acquisition resources, preserve only known-consistent partial evidence. Intentional stop -> Stopped, not failure or EOF. Projection failures do not necessarily invalidate retained state. Do not catch every exception and continue; do not promise safe recovery or even diagnostic allocation under OOM, deadlock or process termination. Design prevention, bounded resources and later watchdog/supervision as appropriate. Avoid unbounded per-packet logs, raw payloads, private paths, identifiers or raw exception text in user-exportable diagnostics. Repeated diagnostic counts and bounded samples may be appropriate; exact taxonomy and budgets open.

## 9. Performance and resource policy

Unattended Cinematic Mode motivates bounded memory, independent capture/processing/render rates, optional bounded disk recording, bounded current evidence/history and explicit eviction. Avoid full-history scans, repeated serialization or graph regeneration on every packet unless justified. With n frames, a single pass with bounded per-frame work scales linearly in n; scanning growing history per frame can approach quadratic work. Track packet size, number of retained records and graph size as independent variables: O(n) alone is not a throughput guarantee.

Establish repeatable measurements before optimization: frame throughput, per-frame cost, latency distribution, peak RSS, retained state size/omissions, queue depth/drop counts when implemented, snapshot cost and redraw responsiveness separately. Scale synthetic cases by both frames and distinct entities; repeat private dense fixture locally; record environment and policy. No invented capacity or latency promises. Long-running live overload policy, queue sizing, disk rotation, render cadence and sustained-load targets are future work; do not implement speculative concurrency now.

## 10. Stage 5A.1 implementation checkpoints

| Checkpoint | Deliverable | Acceptance |
| --- | --- | --- |
| 5A.1a | Session metadata, status, scope/policy and minimal diagnostics types | Validate inputs and invariants; no real capture, OS or renderer dependency. |
| 5A.1b | Replay clock and semantic identity | Decimal precision, equal timestamps, explicit strict regression/empty handling, stable IDs across runs, different scopes isolated, runtime clock independent. |
| 5A.1c | Session orchestration and processor port with test doubles | Ordered processing, start/stop/failure/close, cancellation and cleanup, consistent immutable queries, no mutation across sessions, no live context. |
| 5A.1d | Acceptance/regression closeout | Synthetic sources verify lifecycle, errors, repeated snapshots and isolation; full existing suite passes; document measured behavior and limitations. |

Sequence: agree this contract, implement primitives and tests, then 5A.2 extracts shared processing from existing producer/receiver orchestration with compatibility and security tests; 5A.3 integrates real offline graph; 5A.4 reference 2D integration; 5A.5 reproducible regression lab. Keep implementation PRs based on the desktop pivot branch. Public automated fixtures are synthetic only. Private fixture library and identifying graph exports, raw capture digests/paths and host data stay outside Git.

Required additional acceptance scenarios: successful zero-frame replay, invalid source and timestamp metadata, exact equal and decreasing timestamps, early stop, failure before/after accepted evidence, processor error without corrupt partial output, source close even on failure, idempotent close, illegal operations, deep snapshot isolation, T+0/+120/+0 query equivalence, two runs same source/different runtime IDs, overlapping addresses/names in distinct scopes, bounded omission visible, and no external network/OS host collector calls. Real protocol/graph parity is a later integration gate, not asserted by fake-source tests.

## 11. Review boundary

This is the detailed follow-up to the merged OAIOS Stage 5A roadmap (PR #53). Agreed direction is distinct from candidate implementation details. The fixture checks confirm that strict validation alone will reject legitimate recordings. Proceed with 5A.1a primitives independently; settle canonical key encoding and supported scope selection, final lifecycle/cancellation/empty-query behavior and minimal public signatures in their respective checkpoints. Audit maximum lateness and implement/test the explicit bounded ordering adapter before accepting a nonmonotonic fixture in unified replay. Verify query non-destructiveness and actual process/state boundaries during 5A.2. Exact diagnostics codes, retention budgets, performance targets, monitoring, worker/IPC/desktop architecture and UI controls remain open or deferred. No implementation changes, new benchmark results or test executions are claimed.
