# Acceptance gates

| Gate | Evidence required | Hold condition |
|---|---|---|
| Bootstrap | Strict parser, project discovery, hashes, skill validator, independent pilot, bounded tool tests, restart record | Missing role, drift, unsafe active integration or unsupported completion claim |
| Task | Requirements, scoped diff, negative oracle, unit and adjacent integration checks, independent handoff | Failed, masked or unrun required check |
| Policy and data | Replay and denial, stop, revocation, budget race, fail-closed provider limits, synthetic leak markers, restore with tombstones | Any private export, unintended effect, unexpected spend or unresolved critical finding |
| Device | Real build, lock and permission changes, offline reboot, observed outcome, unknown-effect reconciliation | Stale write, false success or missing required hardware evidence |
| Model | Versioned sealed cases, per-language denominators and verified outcomes, cold/warm pressure and latency, control and fallback | Critical regression, forbidden retrieval or loss of resource margin |
| Release | Independent QA, reviewer and security findings resolved, supported scope documented, owner acceptance, encrypted restore, rollback and sustained trial | Missing recovery proof or security, cost or performance exceptions |

Use reference §§13,16,18 for scoped targets. Proposed minima include 95% simple commands per language, 90% multi-step, 95% supported dry runs, 90% recall@5 and 95% clear speech critical slots. Zero invalid dispatches, forbidden retrievals, stale writes or false success. Never infer quality from repeated prompts alone. Preserve exact failing evidence separately. Review every material change again after fixes.
