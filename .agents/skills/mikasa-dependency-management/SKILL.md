---
name: mikasa-dependency-management
description: "Add or update a MIKASA dependency, model, skill or MCP server"
---

# Add or update a MIKASA dependency, model, skill or MCP server

Start with reference/kit/MIKASA.md §05,15, publisher and platform.

1. Check for existing capability, then compare official repository, release, license, redistribution rights and artifact hashes.
2. Inspect manifests, hooks, network defaults, transitive risks and advisories. Pin compatible versions and hashes in isolation.
3. Test a clean locked install and minimal offline call. Confirm discovery, permissions, cleanup and rollback without global edits.

Return provenance record, lock, license and smoke evidence.

**On failure**

Quarantine uncertain artifacts or use a labeled local fallback. Never enable telemetry implicitly.
