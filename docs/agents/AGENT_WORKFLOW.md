# Engineering cycle

1. **Understand.** Read AGENTS, security, status, the [registry](../development/TASK_REGISTRY.md), relevant requirements, design, callers and previous evidence. Reconcile untracked work.
2. **Decompose.** Record every registry column before assigning work. Reject cycles and overlapping writable paths. Give each task a verifiable output, negative oracle and stop conditions.
3. **Research.** Resolve uncertain API, license, capacity or architectural claims via researcher or architect. Attach primary sources and version evidence. Keep proposals separate from approved contracts.
4. **Implement.** Assign named profiles with only applicable skills. Parallelize independent ready nodes up to three children. Use disjoint paths here. Once a baseline commit exists, use isolated worktrees for substantial independent changes. One writer per shared artifact and one exclusive GPU slot. Do not start resident agents.
5. **Test.** Independent QA checks real observed functionality, unit, contract, integration and failure paths. Record skipped coverage.
6. **Review.** Assign a separate read-only reviewer for significant diffs and security review for permissions, secrets, external services, personal data or device effects. Preserve reproduction details.
7. **Fix.** Return severity, exact failing input, expected state and location to the implementing owner. Repeat affected tests and review.
8. **Integrate.** The orchestrator inspects diffs including untracked files, accepts contract changes explicitly and preserves unrelated changes. Never reset someone else's work.
9. **Verify.** Re-run affected and cross-module checks on the merged state. Apply [quality gates](../development/QUALITY_GATES.md). Match each criterion to evidence, consume all [handoffs](../development/AGENT_HANDOFFS.md) and distinguish resource estimates from usage.
10. **Document.** Only the orchestrator writes shared status. Update registry, requirements, decisions, known issues, changes, benchmark record and next task where affected. Record blockers even when work remains unfinished.

Use the [mapping](AGENT_SKILL_MATRIX.md) and [permission boundaries](AGENT_PERMISSIONS.md). When a host lacks role selection, give a fresh child the exact profile path, required instructions, task and minimum inputs. Label this fallback explicitly. Do not imply native activation.
