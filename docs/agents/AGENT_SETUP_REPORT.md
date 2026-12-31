# Bootstrap result · 2026-12-31

**Ready for M0 evidence collection with limitations.** No product implementation or device work. Project-only settings. No external push, cloud deployment, paid API route, automatic upgrade or change to parent permission controls.

| Check | Evidence and disposition |
|---|---|
| Reference integrity | Compared the HTML and Markdown text, links and all five embedded SVGs. Read every kit member. Rejected path traversal, duplicate paths, symlinks and excess size before extraction into reference/kit. SHA-256 of both originals and all 14 extracted members checked against source bytes. |
| Codex | Windows app 26.1218.14179.0, CLI 0.180.0-alpha.5.1, trusted E:\Mikasa. No prior project config. User config SHA-256 unchanged after the pilots. |
| Roles | [17 profiles](AGENT_REGISTRY.md), [scope map](AGENT_RESPONSIBILITIES.md) and [skill map](AGENT_SKILL_MATRIX.md). Strict startup exit 0 and model-visible prompt lists all names. All 171 requested responsibility bullets matched the profiles and scope map. No role declares sandbox, provider or approval overrides. |
| Capacity | [agents] max_concurrent_threads_per_session = 3 excludes the primary. Current desktop advertised four total slots. No attempt to exceed the requested limit. No feature flag overrides. |
| Skills | [26 local plus two upstream](../skills/SKILLS_REGISTRY.md). Metadata, mapping and discovery verified. [Activation and pins](../skills/SKILL_INSTALLATION_REPORT.md). |
| Pilot | [Three handoffs](../development/PILOT.md). Parallel research and QA, independent review and fixes. Three native roles also ran on supplied evidence. Other 14 roles have discovery evidence only. |
| Security | [Parent permissions](AGENT_PERMISSIONS.md) preserved. Unrestricted desktop session means procedural controls matter. Kit SQL lacks a hard service cap. [Findings and mitigations](../../KNOWN_ISSUES.md). |
| Tools | [Inventory](../development/TOOL_INVENTORY.md). Headroom 0.46.0 installed locally and disabled after failed reduction. No unreviewed integration enabled. |
| Persistence | [Task ledger](../development/TASK_REGISTRY.md) and [next task](../../NEXT_TASK.md) identify M0-01. Recheck in a new process with python -B tools/verify_bootstrap.py. |

## Model selection

The live collaboration catalog offered gpt-6.3-astra with low, medium, high, xhigh, max, ultra and persistent. The gpt-6.2-astra, gpt-6.2-sol, gpt-6.1-terra, gpt-6.1-sol, gpt-6-astra and gpt-6-sol entries offered low through ultra. The gpt-6-luna and gpt-5.6-luna entries offered low through max. The bundled CLI list also includes legacy and internal entries. No availability inferred from bundled names alone.

The current parent uses gpt-6.3-astra high. Complex or consequential assignments remain with Astra high. Research, routine QA and documentation use gpt-6.2-sol medium. Escalate hard cases to the parent. If availability changes remove both model fields from affected profiles to inherit before retesting. Do not change user defaults.

## Repeat and resume

1. Open a fresh thread at the trusted E:\Mikasa root to load new profiles, AGENTS.md, skills and the child cap. No full application restart was needed for new CLI sessions. Existing desktop threads may retain their original tool catalog. If stale, quit and reopen Codex at this root and check again.
2. Use the [root checks](../../README.md). For a native test request a fresh-context mikasa_qa review of supplied synthetic evidence, with the 12-field handoff. Confirm the role and actual test result independently. If the packaged shell fails, perform file checks through the working desktop session without weakening controls.
3. Verify [workflow](AGENT_WORKFLOW.md), repository status and the [M0 ledger](../development/TASK_REGISTRY.md). Do not launch M0 implicitly. Use the disabled Headroom diagnostic separately from the passing bootstrap checks.

## Copilot SDK compatibility recheck · 2026-12-31

The current host is Copilot SDK in VS Code. This session exposes a generic one-off subagent task tool, not the 17 MIKASA profile names as directly selectable agent types. M0 performance, DevOps, AI engineering and QA tasks ran as `general-purpose` children; each received the corresponding existing `.codex/agents/*.toml`, task-specific scope and applicable skill instructions. The selected model was not exposed by the task tool and no model preference or permission setting was overridden. These instructions constrain the work but are not an isolation boundary.

The session skill tool loaded `mikasa-orchestration`, `mikasa-hardware-benchmarking`, `mikasa-official-research`, `mikasa-python-engineering`, `mikasa-testing` and `ponytail` from the existing project source. For portability to the native Copilot harness, `.agents/skills/` remains authoritative and its complete skill directories are mirrored byte-for-byte into `.github/skills/`. `.github/copilot-instructions.md` points to the shared root `AGENTS.md`. No `.github/agents/` files were added: current work uses the documented one-off subagent path, and native custom-agent discovery could not be verified through this SDK task tool.

Official references checked on 2026-12-31: [Agent Skills](https://code.visualstudio.com/docs/agents/reference/agent-skills-reference), [custom-agent files](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference), [subagents](https://code.visualstudio.com/docs/agents/run/subagents), [custom instructions](https://code.visualstudio.com/docs/agents/reference/custom-instructions-reference), and [migration](https://code.visualstudio.com/docs/agent-customization/migrate-customizations). The Copilot bootstrap path checks the instruction pointer, skill counts and exact mirror bytes. It does not claim to verify native custom-agent discovery.

`python -B tools/verify_bootstrap.py --host copilot` passed its static project and Copilot-file checks. `python -B -m unittest discover -s tools -p test_verify_bootstrap.py -v` passed 7 tests, including fallback for an unavailable, failing or timed-out Codex probe and explicit host selection. Automatic selection now uses a five-second, read-only `codex --version` probe and falls back to Copilot if that probe fails. The Codex-only invocation failed in this environment because `codex` is not installed; no Codex settings or host controls were changed.
Official references consulted include [subagents](https://developers.openai.com/codex/subagents), [skills](https://developers.openai.com/codex/skills), [MCP](https://developers.openai.com/codex/mcp) and the installed-version source links in [pilot evidence](../development/PILOT.md).
