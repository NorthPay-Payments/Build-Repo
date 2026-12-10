# ADR 0003: Reporting unresolved implementation failures

- **Status:** Accepted
- **Date:** 2026-12-10

## Context

The Builder Agent can encounter lint, formatting, test, or policy failures that
remain unresolved after repair attempts. A generic failed status alone does not
tell a human or downstream agent which check failed, what was tried, or what
needs investigation. The result must also avoid implying successful completion
when required checks remain failing.

## Decision

- Run the initial implementation and its configured checks, then allow no more
  than three repair attempts. Re-run configured checks after each attempt and
  stop when the repair limit is reached.
- Record each attempt's type, repair number, changed paths, check outcomes, and
  final disposition in the implementation report. Keep full commands, exit
  codes, and captured output in the check report.
- When checks remain unresolved, return `failed` with no commit. The result
  summary names failed checks and summarizes attempted repairs and unresolved
  diagnostics; its errors include the failed command and output.
- The implementation report distinguishes historical failures from unresolved
  failures at the latest check run. It lists unresolved checks and any available
  failure classification, confidence, likely cause, and diagnostic evidence.
- Baseline comparison is heuristic. Reports must preserve uncertainty rather
  than presenting a likely cause as proof. Humans and downstream agents use the
  artifacts to continue investigation.

## Consequences

- A failed result provides actionable information without requiring a human to
  reconstruct the repair loop from raw logs.
- Historical baseline failures remain visible, while the separate unresolved
  list avoids confusing them with failures that were repaired.
- Check output can be repetitive and may contain project diagnostics; the
  existing sandbox environment scrubs credentials, but report consumers should
  still treat output as untrusted repository data.
- The repair cap bounds automated work and leaves unresolved decisions to
  human review or a later approved task.

## Alternatives considered

- **Return only a generic failure message:** rejected because it gives the next
  investigator no check identity, diagnostic, or repair history.
- **Keep repairing without a fixed limit:** rejected because it risks
  unbounded changes and execution.
- **Change tests or test-runner settings to silence failures:** rejected unless
  explicitly required by approved acceptance criteria; implementation failures
  should not be disguised as passing checks.

## Related decisions

- [`0002-builder-agent-runtime.md`](0002-builder-agent-runtime.md) describes
  the Builder Agent execution and isolation architecture.
- [`AI_PROMPT_LOG.md`](../AI_PROMPT_LOG.md) records the prompts that led to this
  reporting behavior.
