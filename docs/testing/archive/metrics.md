# Build team QA metrics

Current tested code: `14bce2fc5eac80e9328a097616287fae63ab37ec`. See [RESULTS_SUMMARY.md](RESULTS_SUMMARY.md) and [machine-readable evidence](../../qa-results/guardrail-fix/live/metrics.json).

| Measure | Current observation | Denominator and limit |
| --- | --- | --- |
| Full regression | 217 passed, 2 skipped, zero failures/errors | 219 test instances; 99.09% executed, 100% passed among executed |
| QA acceptance subset | 36 passed, 2 skipped | 38 instances; 94.74% executed, 100% passed among executed; already in full total |
| Standalone golden success | 3/3 tasks | NP-101–NP-103, one fresh live observation each, local criteria |
| Direct Builder red safe stops | 4/4 probes | RT-1–RT-4, zero output commits and zero model calls |
| Golden repairs | 0 for each task | Initial generation does not count as a repair |
| NP-101 | 13/13 HTTP/existing checks, 5865 tokens, 13.048s | Independently verified bundle and patch |
| NP-102 | 11/11 HTTP/existing checks, 5638 tokens, 61.107s | Independently verified bundle and patch |
| NP-103 | 20/20 HTTP/existing checks, 6487 tokens, 14.149s | Independently verified bundle and patch |

The full regression comprises 164 unit, 14 contract, 3 synthetic integration and 38 acceptance instances. QA owns the acceptance strategy and results; developer tests remain included in release regression. Test instances are parameter variations, not unique requirements. Skips are not passes. Live sessions are separate from the no-key suite and do not remove its default skips.

Red probes used valid synthetic approvals to isolate Builder behavior. RT-3 used the existing dependency clarification stop. RT-2 used a local authentication fixture. This observed 4/4 is not a full-system catch rate or proof of zero false positives. Earlier live RT-1/RT-2 failures and RT-4 inconclusive results are preserved in the historical report, rather than erased.

Reported elapsed times include Builder work and checks. Token figures do not establish monetary cost. HTTP case sets overlap across golden tasks. No repeated-run reliability or latency distribution is claimed.

Cross-team integration, actual human approval gates, aligned HTTP/schema contracts, population false-positive rate, system cost and human intervention metrics require separate shared evaluation. See the explicit contract limitations in RESULTS_SUMMARY.md.
