---
name: mikasa-architecture
description: "Propose a MIKASA boundary, ADR or compatibility change"
---

# Propose a MIKASA boundary, ADR or compatibility change

Start with reference/kit/MIKASA.md §06–08 and 18, current consumers.

1. Trace one offline and one private request. Keep the core dependent only on typed ports and map privilege crossings.
2. Compare reuse against isolation, deployment and RAM costs. Draft a reversible ADR with compatibility window.
3. Trace old and new clients, migration rollback and behavior on lost connectivity. Obtain orchestrator approval before shared edits.

Return ADR proposal, impact list and contract tests.

**On failure**

Keep the existing boundary until incompatible consumers have a migration.
