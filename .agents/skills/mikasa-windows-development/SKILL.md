---
name: mikasa-windows-development
description: "Develop Dell tray, PowerShell diagnostics or scoped Windows automation"
---

# Develop Dell tray, PowerShell diagnostics or scoped Windows automation

Start with reference/kit/MIKASA.md §09,15, standard user and selected target.

1. Review commands, arguments, working directory, timeout and resolved paths including reparse points. Prefer native APIs and literal paths.
2. Restrict named pipes to current user. Revalidate window identity and permissions before UI Automation. Keep startup opt-in.
3. Check locked session, UAC, stale controls, cancellation and readback. Redact paths and host identifiers from reports.

Return scoped helper or probe and failure evidence.

**On failure**

Return WAITING on inaccessible targets. Never elevate or weaken execution policy.
