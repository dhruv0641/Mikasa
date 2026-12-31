# Open issues and limits

| ID | Impact | Evidence and next action |
|---|---|---|
| SEC-01 | Release blocker for M1 paid routes | The immutable kit SQL accepts cap 50001; M1-01 cap enforcement and M1-02 local ledger primitives are verified. Explicit provider/product approval, request-count limits, independent provider cap, authenticated spend authorization and paid dispatch remain unimplemented. Keep paid dispatch off. |
| SEC-02 | Release blocker for memory | Kit deny_store is insert-only. Require checks on reads, updates, derivatives and restored data. Encrypted stores and private networking are unimplemented. |
| ENV-01 | Headroom disabled | Zero reduction and Windows native module block. [Fallback and diagnostic](docs/skills/SKILL_INSTALLATION_REPORT.md). Never change system policy to enable compression. |
| ENV-02 | Nested CLI cannot run shell checks | Packaged Core process identity failure in an ephemeral read-only session. Fresh-context inline role tests and desktop file checks worked. Verify native shell support after a compatible client update. |
| ENV-03 | Limited activation coverage | 14 roles and most skill behaviors await a relevant first assignment. Read-only profiles depend on conduct and inherited permissions. Google Flow tool-spec warning is unrelated and untouched. |
| ENV-04 | No committed base | GitHub owner/repository and empty remote were verified. Local `mikasa/development` and `origin` are configured; establish the reviewed first baseline commit before using linked worktrees. |
| ENV-05 | Ignored working files | Automatic approval review blocked removal of bootstrap staging trees and temporary scripts. They remain under .local/ alongside the isolated package directory and pilot evidence. Only .agents/skills contains the installed project skills. |
| M0 | Model and device readiness outstanding | M0-01 inventory and M0-02 source manifest are independently accepted, but available RAM is 3.9/2.4 GiB below the proposed 7 GiB model-launch budget and thermal telemetry is unknown. No inference benchmark exists. OnePlus checks need authorized physical access. No cloud resources have been provisioned. A second physical backup medium remains unconfirmed. |
