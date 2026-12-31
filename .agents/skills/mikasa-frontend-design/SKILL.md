---
name: mikasa-frontend-design
description: "Build MIKASA dashboard views or permission states"
---

# Build MIKASA dashboard views or permission states

Start with reference/kit/MIKASA.md §08,17, approved states and synthetic events.

1. Reuse existing components and applicable host design and responsive skills. Use restrained cyan, dark contrast, text labels and a persistent stop.
2. Model pending, denied, stale, offline and unknown explicitly. Bind approval previews to exact target and revision.
3. Test keyboard, focus, zoom, narrow layouts, lost heartbeat and unacknowledged stop with synthetic traces.

Return responsive UI patch and accessibility evidence.

**On failure**

Disable stale writes and label missing observations.
