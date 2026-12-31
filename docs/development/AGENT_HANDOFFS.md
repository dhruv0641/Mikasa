# Return format

One field per line, in order. State none or not run with reason when appropriate. Include exact commands and concise evidence locations. The orchestrator alone records acceptance.

```text
TASK:
AGENT:
STATUS:
REQUIREMENTS:
FILES_CHANGED:
TESTS_EXECUTED:
TEST_RESULTS:
EVIDENCE:
DECISIONS:
BLOCKERS:
KNOWN_LIMITATIONS:
NEXT_ACTION:
```

See [pilot records](PILOT.md).

## M0-01 · Read-only Copilot task-agent handoffs

The current Copilot SDK did not expose MIKASA profile names as agent types. Each specialist below ran through the generic one-off subagent tool with the named TOML profile and skill instructions supplied. File scopes were disjoint; only the orchestrator updated tracked project records.

```text
TASK: M0-01 · M0-HW Dell inventory
AGENT: mikasa_performance (generic Copilot subagent; profile and skill supplied)
STATUS: Inventory complete; model readiness blocked
REQUIREMENTS: M0-HW; NEXT_TASK.md; reference §§03–05,16
FILES_CHANGED: .local/bench/M0-01/performance/{idle_20261231T141824.json,development_20261231T141842.json,paired_20261231T141916.csv,handoff_20261231T141916.txt}
TESTS_EXECUTED: Read-only probe twice after script and policy inspection; power, battery, thermal and disk queries. No builds, installs or models.
TEST_RESULTS: Windows 11 build 26300; i5-12500H, 12/16 cores; 15.7 GiB RAM, 3.1/4.6 GiB available; RTX 3050 Laptop, driver 581.95, 4096/3964 MiB VRAM; 488.4 GiB aggregate fixed-disk free; Balanced and AC charging. Thermal zones unavailable.
EVIDENCE: Paired raw snapshots and CSV are ignored under .local/bench/M0-01/performance; persistent redacted summary in BENCHMARK_RESULTS.md.
DECISIONS: Proposed model launch needs >=7 GiB available (5 GiB incremental plus 2 GiB reserve). Current snapshots miss by 3.9/2.4 GiB. Free VRAM margin and aggregate disk do not prove model fit or per-volume capacity.
BLOCKERS: RAM headroom is below proposed model budget; thermal telemetry and sustained-load evidence unavailable.
KNOWN_LIMITATIONS: Normal-development sample was routine repository work, not stress; no model latency, power, temperature or load measured.
NEXT_ACTION: Keep model runs gated; recheck resources when the documented margin is available.
```

```text
TASK: M0-01 · Windows toolchain inventory
AGENT: mikasa_devops (generic Copilot subagent; profile and skill supplied)
STATUS: Inventory complete; compatibility unproven
REQUIREMENTS: M0-HW; Windows/Android development readiness
FILES_CHANGED: .local/bench/M0-01/devops/toolchain-readiness-20261231T141729Z.md
TESTS_EXECUTED: Read-only presence/version/architecture/policy checks and direct nvidia-smi/ADB version queries; no builds.
TEST_RESULTS: Python 3.11.9 AMD64, Git 2.55.0; VS C++ and CMake components present but cl/CMake not on normal PATH; Java 25.0.4 and Android SDK ADB 1.0.41 outside PATH; Kotlin compiler and NVCC not detected.
EVIDENCE: Local report under .local/bench/M0-01/devops; persistent summary in BENCHMARK_RESULTS.md.
DECISIONS: No installs, environment changes or compatibility pass inferred from presence alone.
BLOCKERS: Native, CUDA and Android builds were not established; Kotlin/NVCC absent from PATH.
KNOWN_LIMITATIONS: No Gradle/AGP check, connected device inspection, compiler activation or build.
NEXT_ACTION: Verify exact project-required versions only when a later scoped build task identifies them.
```

```text
TASK: M0-01 · Candidate and benchmark preparation
AGENT: mikasa_ai_engineer (generic Copilot subagent; profile and skill supplied)
STATUS: Preparation complete; no model selected or benchmark run
REQUIREMENTS: M0-MODEL preparation; reference §§05,16
FILES_CHANGED: .local/bench/M0-01/ai/handoff.md
TESTS_EXECUTED: Local PATH/script inventory only; no network, inference process or benchmark.
TEST_RESULTS: llama-bench, llama-server and llama-cli absent from PATH; no GGUF search result is used as verified evidence. No performance or quality metric measured.
EVIDENCE: Local preparation handoff; authoritative candidate list and benchmark procedure in reference/kit/MIKASA.md and reference/kit/README.md.
DECISIONS: Preparation order proposes Qwen2.5-1.5B text control, Qwen3.5-2B main candidate, then 4B challengers; this is not selection.
BLOCKERS: M0-02 artifact/runtime/license pins and M0-04 resource gate.
KNOWN_LIMITATIONS: The handoff's initial “M0-01 unrun” note predates the later hardware snapshots; this is historical preparation status, not current inventory status.
NEXT_ACTION: Research exact artifacts in M0-02; run only after resource and identity gates pass.
```

```text
TASK: M0-01 · Independent inventory acceptance
AGENT: mikasa_qa (generic Copilot subagent; profile and skill supplied)
STATUS: Inventory acceptance supported; model readiness blocked
REQUIREMENTS: M0-HW acceptance and M0-01 resource budget
FILES_CHANGED: None
TESTS_EXECUTED: Read-only artifact review; no host/device commands.
TEST_RESULTS: Snapshot values and budget deltas reconcile. M0-01 may be VERIFIED as inventory after owner-confirmed Dell target is accepted.
EVIDENCE: Specialist handoffs and raw local artifacts under .local/bench/M0-01; persistent summary in BENCHMARK_RESULTS.md.
DECISIONS: Keep inventory completion separate from model readiness.
BLOCKERS: RAM shortfall and unknown thermal telemetry block model readiness; phone, native build and CUDA compatibility remain unverified.
KNOWN_LIMITATIONS: Idle utilization not recorded; routine development is not representative sustained load; disk is aggregate. “No GGUF found” was not independently evidenced and is not claimed.
NEXT_ACTION: Orchestrator records M0-01 and keeps dependent benchmark gates closed.
```

```text
TASK: M0-02 · Runtime and model-source manifest review
AGENT: mikasa_qa (generic Copilot subagent; profile and skills supplied)
STATUS: Source manifest accepted; no candidate or runtime selected
REQUIREMENTS: M0-MODEL; published-source identity, license and safe future acquisition path
FILES_CHANGED: None
TESTS_EXECUTED: Reviewed public-source claims and the proposed acquisition commands only; no fetch, clone, download, install, build, benchmark or runtime command executed.
TEST_RESULTS: Confirmed key release, commit, license and build claims; required third-party GGUF claims to remain qualified. Corrected the proposed path to an explicit upstream clone, quoted the peeled tag ref for PowerShell, and added a stop before an existing target directory.
EVIDENCE: Tracked docs/development/M0_MODEL_MANIFEST.md and complete ignored local handoff under .local/bench/M0-02/research/.
DECISIONS: M0-02 is source research only. Recheck LFS hashes against downloaded bytes before later use; do not infer measured compatibility or candidate quality.
BLOCKERS: No downloaded-file hash, local runtime, device compatibility or benchmark evidence exists.
KNOWN_LIMITATIONS: The current Dell is below the proposed RAM launch gate; OnePlus access is not available.
NEXT_ACTION: Keep M0-04 blocked until the 7 GiB available-RAM gate is measured; proceed only with independent ready work.
```

## M1-01 · Budget-cap migration review

```text
TASK: M1-01 · Monthly budget cap migration
AGENT: mikasa_qa (generic Copilot subagent; profile and skills supplied)
STATUS: Initial QA was PARTIAL; atomicity and negative-update gaps were reported
REQUIREMENTS: SEC; B13; 0–50000 paise service cap
FILES_CHANGED: None
TESTS_EXECUTED: Initial six-test synthetic SQLite suite and independent boundary checks; no device, network, model, install or paid action.
TEST_RESULTS: Zero default, 50000 boundary, insert/update cap rejection and valid-row preservation were confirmed. Initial review found negative updates untested and migration rollback dependent on an unverified caller transaction.
EVIDENCE: Main added brain/storage.py and expanded tests/test_budget_cap_migration.py to nine tests; the corrected runner path was independently reproduced and reviewed by mikasa_reviewer.
DECISIONS: Keep the immutable prototype SQL unchanged. No paid request path is enabled by this migration.
BLOCKERS: No owner-approval flow, reservation ledger, provider cap or paid dispatch exists.
KNOWN_LIMITATIONS: QA did not independently rerun the corrected nine-test suite; the code-review follow-up reproduced the failure path and confirmed rollback.
NEXT_ACTION: Continue M1 with reservation and reconciliation primitives; retain the paid-route release blocker.
```

```text
TASK: M1-01 · Verify migration transaction fix
AGENT: mikasa_reviewer (Copilot code-review agent)
STATUS: Prior atomicity finding CLOSED
REQUIREMENTS: SEC; B13; migration integrity
FILES_CHANGED: None
TESTS_EXECUTED: Reproduced over-cap migration failure through the actual runner and ran the nine focused tests.
TEST_RESULTS: Failure left the pre-existing row unchanged, no budget triggers, zero migration ledger rows and no open transaction. The same runner is used by tests.
EVIDENCE: brain/storage.py, migrations/0001_enforce_monthly_budget_cap.sql and tests/test_budget_cap_migration.py.
DECISIONS: BEGIN IMMEDIATE and rollback-on-failure close the prior finding; checksum insertion shares the migration transaction.
BLOCKERS: None for the prior atomicity finding.
KNOWN_LIMITATIONS: The schema_migration metadata table itself is created before the transaction and remains empty after a failed migration; this has no cap-enforcement effect.
NEXT_ACTION: Keep paid dispatch disabled until authorization, reservations, reconciliation and provider-side limits are implemented.
```

## M1-02 · Initial independent review findings

```text
TASK: M1-02 · Local budget ledger security review
AGENT: mikasa_security (security-review agent)
STATUS: One MEDIUM finding returned; paid dispatch integration not accepted
REQUIREMENTS: SEC; B13; immutable dispatch evidence and bounded cost
FILES_CHANGED: None
TESTS_EXECUTED: Synthetic SQLite security checks; no network, device, model, install or paid action.
TEST_RESULTS: Reproduced release after deleting an unknown effect and downgrading its task to cancelled. Owner approval, provider-side limits, paid dispatch gating and independent cost reconciliation remain absent.
EVIDENCE: Security review of brain/budget.py and migrations/0002_reservation_settlement.sql; report states release changed totals from (10, 0, 10) to (10, 0, 0).
DECISIONS: Close the mutable-evidence bypass before accepting M1-02. Keep paid dispatch disabled.
BLOCKERS: Dispatch/effect history was mutable; provider approval and independent external reconciliation are not implemented.
KNOWN_LIMITATIONS: The local ledger alone cannot guarantee an external provider bill or independently verify caller-supplied settlement amounts.
NEXT_ACTION: Add monotonic task/effect transitions, immutable effect/reservation evidence and a regression reproducing the exact SQL-tampering path.
```

```text
TASK: M1-02 · Independent ledger acceptance review
AGENT: mikasa_qa (generic Copilot subagent; profile and skills supplied)
STATUS: Both initial findings CLOSED by main; independent QA accepts the covered local ledger behavior
REQUIREMENTS: SEC; B13; integer paise, concurrency, replay and safe release
FILES_CHANGED: None
TESTS_EXECUTED: Independent review and `python -B -m unittest discover -s tests -v` after remediation.
TEST_RESULTS: Nineteen tests pass. The exact 50000-paise reserve succeeds; deleting dispatched/unknown evidence, rewinding task state and mutating reservation amount are rejected; release remains denied.
EVIDENCE: migrations/0003_preserve_dispatch_evidence.sql and tests/test_budget_ledger.py; follow-up QA result confirms both findings closed.
DECISIONS: Preserve immutable reservations and dispatch history in SQLite; no provider dispatch is added.
BLOCKERS: None for the reviewed local primitives. Owner approval, provider-side limits and paid dispatch remain outside this task.
KNOWN_LIMITATIONS: Local SQLite primitives do not independently authenticate owner approval or reconcile an external provider charge.
NEXT_ACTION: Keep paid dispatch disabled until its owner-approval, provider-cap and reconciliation gates are implemented.
```

```text
TASK: M1-02 · Dispatch-evidence bypass follow-up
AGENT: mikasa_security (security-review agent)
STATUS: Prior MEDIUM bypass finding CLOSED for the reviewed SQL and ledger path
REQUIREMENTS: SEC; B13; release proof must survive ordinary database writes
FILES_CHANGED: None
TESTS_EXECUTED: Read-only review of migration 0003 and the adversarial ledger regression; `python -m unittest tests.test_budget_ledger -v`.
TEST_RESULTS: Ten focused ledger tests pass. Deleting dispatched/unknown effect evidence, rewinding task state and mutating reservation identity/amount are blocked; release remains denied. No remaining concrete path reproduced the prior bypass.
EVIDENCE: migrations/0003_preserve_dispatch_evidence.sql and tests/test_budget_ledger.py.
DECISIONS: Accept the fix for local ledger primitives only; this does not authorize paid dispatch.
BLOCKERS: Provider/product owner approval, request-count bounds, independent provider cap and reconciliation of real external charges remain unimplemented.
KNOWN_LIMITATIONS: The local ledger cannot bound an unrelated provider bill or independently authenticate the owner proof.
NEXT_ACTION: Continue the private-core policy work; retain the paid-route release blocker.
```

## M1-03 · Policy implementation and scoped review

```text
TASK: M1-03 · Deterministic default-deny action policy
AGENT: main orchestrator; security-review agent completed a read-only scoped review; QA explore-agent launch failed
STATUS: Implementation and security review complete; independent QA sign-off pending
REQUIREMENTS: SEC; B13; unknown actions deny; approval-required effects remain gated; prohibited effects remain blocked
FILES_CHANGED: brain/policy.py; tests/test_policy.py; directly related status, registry and handoff documentation
TESTS_EXECUTED: Six focused policy tests; `python -B -m unittest discover -s tests -v`; `python -B tools/verify_bootstrap.py`; `python -B -m unittest discover -s reference/kit/tests -v`
TEST_RESULTS: Six policy tests pass; 25 root tests pass; bootstrap verification passes; five immutable kit tests pass. Security review found no vulnerability in the scoped files. The separate QA agent failed to start with `The requested model is not supported`; no independent QA sign-off is claimed.
EVIDENCE: brain/policy.py; tests/test_policy.py; scoped security-review result; completed test commands above
DECISIONS: Keep the module pure and disconnected from real action execution. Unknown raw strings deny; prohibited typed classes block; approval-required classes only return ASK.
BLOCKERS: Independent QA agent unavailable in the current harness because its requested model is unsupported.
KNOWN_LIMITATIONS: The scoped review could not verify real action-to-class mapping or trusted construction of PolicyContext. Authentication, approval proof, executor integration and action-boundary enforcement remain unimplemented.
NEXT_ACTION: Keep the policy disconnected from real actions; obtain independent QA through a supported harness before marking M1-03 VERIFIED.
```
