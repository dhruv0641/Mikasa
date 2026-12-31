# Decision log

Reference ADRs 01–10 in §18 remain the design baseline. No production decision has been benchmarked.

| ID | Bootstrap decision | Revisit when |
|---|---|---|
| D01 | Keep byte-identical references and isolate generated work. Use only the authorized GitHub repository after checking its refs; work on a development branch and never rewrite remote history. | Revisit branch policy only when the owner changes authorization or repository protection requires it. The initially unborn local `main` and unconfigured remote were inspected; the authorized public remote has no branches or commits. Local work now uses `mikasa/development` with `origin` configured; first commit remains pending. |
| D02 | Use project TOMLs and a single-writer Markdown ledger. Limit to three spawned threads. | Actual contention or a Codex schema change requires review. |
| D03 | Route architecture, security, review, implementation and integration to Astra high. Sol medium handles routine research, QA and documentation. | Escalate difficult cases to the orchestrator. Revalidate the catalog after upgrades. |
| D04 | Use instruction-only Caveman and Ponytail. Disable Headroom after zero savings and Windows native incompatibility. Preserve originals and fold exact repeats locally. | A reviewed release passes real reduction and exact recovery without changing security policy. |
| D05 | Keep `.agents/skills/` canonical and mirror its complete contents byte-for-byte to Copilot's `.github/skills/` path. Root `AGENTS.md` remains the shared project guidance; `.github/copilot-instructions.md` points to it. Invoke one-off Copilot task agents with existing role TOML and mapped skill instructions instead of maintaining duplicate role bodies. | Revisit if the current Copilot SDK exposes and verifies reusable workspace agents or if skill-location support changes. |

For new ADRs include issue, requirement IDs, alternatives, evidence, cost and privacy impact, affected callers, migration, rollback, owner and review trigger.
