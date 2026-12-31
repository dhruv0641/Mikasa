# Pilot evidence · 31 December 2026

Two fresh desktop children worked concurrently with separate scopes. Research used vendor sources and CLI help. QA used the immutable kit, in-memory DB and synthetic loopback. A separate reviewer examined the configuration. The desktop tool accepts a task name and model. Each child explicitly loaded its corresponding project TOML and relevant skill files. The summaries below normalize the returned handoffs to ledger states and omit unrelated tool metadata. No child wrote project files.

## Research

```text
TASK: B-R
AGENT: mikasa_researcher
STATUS: VERIFIED
REQUIREMENTS: B01 B04
FILES_CHANGED: None
TESTS_EXECUTED: codex --version, codex --help, codex app-server --help, codex debug --help, git status --short
TEST_RESULTS: codex-cli 0.180.0-alpha.5.1. Official configuration limits children separately from the primary.
EVIDENCE: OpenAI subagent guide and matching release sources linked below
DECISIONS: Set agents.max_concurrent_threads_per_session to 3. Preserve parent permissions. Read-only instructions are behavioral.
BLOCKERS: None for research
KNOWN_LIMITATIONS: Displayed slots alone cannot establish which configuration layer set them.
NEXT_ACTION: Recheck discovery in a fresh trusted-root session.
```

Sources checked against the [official guide](https://developers.openai.com/codex/subagents), [release configuration](https://github.com/openai/codex/blob/60f8337/codex-rs/core/src/config/mod.rs#L2853-L2864) and [role loader](https://github.com/openai/codex/blob/60f8337/codex-rs/agent-roles/src/loader.rs#L22-L110).

## QA

```text
TASK: B-Q
AGENT: mikasa_qa
STATUS: VERIFIED
REQUIREMENTS: B14
FILES_CHANGED: None
TESTS_EXECUTED: python -B -m unittest discover -s reference/kit/tests -v and synthetic SQLite via python -B -
TEST_RESULTS: 5 passed, 0 failed, 0 skipped. Zero default. Spend and reserve of one paise each raised SQLITE_CONSTRAINT_CHECK.
EVIDENCE: reference/kit/contracts/schema.sql and reference/kit/tests/test_core.py. Both denied writes left (0,0,0).
DECISIONS: With checks deliberately disabled on a separate disposable connection, readback detected (0,1,0) and (0,0,1).
BLOCKERS: None after correcting the temporary harness connection lifetime.
KNOWN_LIMITATIONS: Initial harness raised sqlite3.ProgrammingError: Cannot operate on a closed database. No live billing, policy, device or model coverage.
NEXT_ACTION: Retain independent denial and readback checks in tools/verify_bootstrap.py.
```

## Review

```text
TASK: B-V
AGENT: mikasa_reviewer
STATUS: REVIEW
REQUIREMENTS: B03 B04 B05 B13 B14
FILES_CHANGED: None
TESTS_EXECUTED: git status --short, codex app-server --strict-config --print-startup-config > $null, python -B tools/headroom_stdio.py, static TOML and optimized bytecode checks
TEST_RESULTS: Parser exit 0. 17 roles, 26 plus two skills, hashes and child limit passed. Unisolated launcher refused. Four assertions disappeared under optimization.
EVIDENCE: tools/test_headroom.py original lines 28,49,53,55,58,63–68 and .codex/config.toml
DECISIONS: Medium, replace optimized-away assertions with explicit errors. Medium, bound stalled MCP reads with a child watchdog.
BLOCKERS: Keep Headroom disabled pending actual reduction.
KNOWN_LIMITATIONS: Python audit hooks are partial protection. Recovery ends on process exit.
NEXT_ACTION: Retest timeout, catalog, recovery and reduction under optimized Python.
```

**Orchestrator disposition.** Replaced assertions, added a total watchdog and tested temporary fake servers with optimized Python. A silent process exited on a two-second test deadline. An unexpected tool catalog raised ValueError. The actual server returned an exact 77,490-byte round trip under `python -O -B tools/test_headroom.py`. The reduction gate correctly exited 1. B-V closed with the disabled configuration.

## Native Codex CLI

Fresh ChatGPT-authenticated sessions used `codex exec --strict-config --ephemeral --no-read-memories --subagents --sandbox read-only --web-search disabled --json`. The initial inherited-context spawn could not find an ephemeral rollout. Fresh-context assignments succeeded. The CLI recorded three native spawns, two concurrent and then one independent review. The packaged shell returned `Failed to create unified exec process: registered Core process has no package identity`. One approval request was rejected. No policy or sandbox change was made. File-based checks came from the separate desktop pilot.

A second native pilot supplied minimal data inline and required no child shell. All three roles returned structured results. Research computed remaining 12 OCPU-hours and 72 GB-hours from the reference assumptions without claiming capacity. QA correctly classified the four ledger tuples and identified an accepted cap of 50,001 paise. The orchestrator reproduced all five results in disposable SQLite. Review identified a stale-checkout risk in the absolute MCP working directory. Removed the override and retested at the root. The reviewer could not independently establish live permission inheritance from TOML alone. That evidence comes from the official docs and the parent environment.

| CLI turn | Input | Cached input | Output | Reasoning output |
|---|---:|---:|---:|---:|
| Native shell attempt | 369687 | 342480 | 2109 | 252 |
| Native inline pilot | 115215 | 94156 | 1621 | 27 |

Counts are the two CLI turn.completed usage records. Cached and reasoning counts are subsets. Child and desktop totals were not separately supplied. No inference about provider charges or net token savings. Local transcripts are ignored under .local/native.jsonl and .local/inline.jsonl. No fourth child stress test was attempted.
