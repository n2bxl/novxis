# Stage 5A.1d — Headless session acceptance and regression closeout

**Status:** Proposed closeout; new tests and full M5 regression pending.
Base: f0e56d2 (PR #74 merged), developer-reported post-merge
1,265 passed in 5.50 s on December 13, 2026.
Contract: [ADR 0004](../architecture/0004-evidence-session-contract.md).

## Audit and acceptance boundary

| ADR requirement | Headless implementation / test boundary |
| --- | --- |
| Isolated one-shot lifecycle | Fresh source/processor factories; owner-serialized start, stop, close and terminal queries. |
| Cooperative cancellation | Token supports cross-thread request; no force interrupt. New test requests from a separate thread during read. |
| Ordered application | Strict Decimal order including rejected frames; accepted bounds advance only on APPLIED. |
| Empty and invalid inputs | No time reference for empty accepted selection; finite Decimal offset checks. |
| Consistent partial evidence | Source/policy failure preserves known-consistent view; processor mutation failure blocks snapshot. |
| Cleanup | Attempt after partial open and failure, retry if close fails; reporting interruption still attempts close. |
| Non-destructive queries | Synthetic T+0/+120/+0, deeply immutable view, reentrant queries/close rejected. |
| Stable identities and scoped separation | Real fingerprint/selector derivation composed with synthetic sessions, equivalent keys across runs and separate keys across scopes. |
| Loss and omission | Unknown source loss differs from zero; synthetic bounded retention double reports omissions; incomplete is not network completeness. |
| Offline-only execution | Guard common socket and OS command entry points during synthetic replay. This is a regression check, not a sandbox or proof of every possible side effect. |
| Diagnostics | Fixed descriptors and bounded vocabulary; no arbitrary raw exception text. |

Audit found that the public frozen SessionSnapshot constructor previously
accepted invalid/mutable components when constructed directly, despite
the orchestrator producing typed views. Add explicit value validation
for immutable component types, diagnostic tuple, count and loss domains,
accepted-count/bounds consistency and finite evaluation timestamps at
or after the final accepted observation. This is ordinary input validation,
not protection against malicious Python object mutation. No protocol code
or public method signature changes. Late cancellation after EOF does
not retroactively turn completion into a stop.

## Remaining integration gates (not closed here)

- Real source adapter must verify complete stable recording content,
  enforce frame/interface selection and reject known ambiguous mixed scope.
- Real processor must own independent mutable protocol state, enforce
  retention limits, report omissions and distinguish evidence revision
  from freshness. Accepted frame count is not a semantic graph revision.
  The synthetic view and scope keys are not production node/edge identities.
- Bounded offline reorder policy must be measured and implemented before
  accepting a nonmonotonic fixture. Preserve original timestamps/ordinals;
  strict replay does not silently sort, clamp or skip.
- Audit shared ARP/NDP/mDNS processing, immutable typed graph projection,
  actual query non-destructiveness and privilege/transport boundaries
  during 5A.2/5A.3. Preserve legacy CLI and live 2D behavior.
- No live acquisition, actual loss guarantee, desktop host choice, 3D,
  scheduling, throughput target or new protocol support in this checkpoint.

## Acceptance procedure

```sh
python -m pytest tests/session/test_headless_acceptance.py -v
python -m pytest tests/session -q
python -m pytest -q
```

Expected additional cases: 23. Expected complete session suite: 247;
full regression: 1,288. Counts are from source inspection, not test execution.
Record actual M5 results, review the contract and squash merge into the
architecture branch only after acceptance. Repeat full regression after merge.
The next implementation checkpoint is 5A.2, shared processing extraction;
start with a source audit and parity tests before altering legacy adapters.
