# Specialists

The main session owns integration. See [pilot evidence](AGENT_SETUP_REPORT.md) for activation status. Each assignment narrows these defaults.

| ID | Profile | Model / effort | Reference chapters |
|---|---|---|---|
| 01 | [mikasa_architect](../../.codex/agents/mikasa_architect.toml) | gpt-6.3-astra / high | 03–08,18 |
| 02 | [mikasa_researcher](../../.codex/agents/mikasa_researcher.toml) | gpt-6.2-sol / medium | 19 and cited chapter |
| 03 | [mikasa_ai_engineer](../../.codex/agents/mikasa_ai_engineer.toml) | gpt-6.3-astra / high | 05,07,10,16 |
| 04 | [mikasa_backend](../../.codex/agents/mikasa_backend.toml) | gpt-6.3-astra / high | 06–08 |
| 05 | [mikasa_memory](../../.codex/agents/mikasa_memory.toml) | gpt-6.3-astra / high | 08,12,17 |
| 06 | [mikasa_learning](../../.codex/agents/mikasa_learning.toml) | gpt-6.3-astra / high | 12–14 |
| 07 | [mikasa_android](../../.codex/agents/mikasa_android.toml) | gpt-6.3-astra / high | 06,09,10,15 |
| 08 | [mikasa_windows](../../.codex/agents/mikasa_windows.toml) | gpt-6.3-astra / high | 09,15,17 |
| 09 | [mikasa_perception](../../.codex/agents/mikasa_perception.toml) | gpt-6.3-astra / high | 06,09,10,16 |
| 10 | [mikasa_frontend](../../.codex/agents/mikasa_frontend.toml) | gpt-6.3-astra / high | 08,15,17 |
| 11 | [mikasa_integrations](../../.codex/agents/mikasa_integrations.toml) | gpt-6.3-astra / high | 09,11,15 |
| 12 | [mikasa_performance](../../.codex/agents/mikasa_performance.toml) | gpt-6.3-astra / high | 03–05,16 |
| 13 | [mikasa_security](../../.codex/agents/mikasa_security.toml) | gpt-6.3-astra / high | 03,08,11,15,17 |
| 14 | [mikasa_qa](../../.codex/agents/mikasa_qa.toml) | gpt-6.2-sol / medium | 02,13,16,18 |
| 15 | [mikasa_devops](../../.codex/agents/mikasa_devops.toml) | gpt-6.3-astra / high | 03,15,17 |
| 16 | [mikasa_reviewer](../../.codex/agents/mikasa_reviewer.toml) | gpt-6.3-astra / high | 15,18 and affected chapters |
| 17 | [mikasa_documentation](../../.codex/agents/mikasa_documentation.toml) | gpt-6.2-sol / medium | 02,18,19 |

The orchestrator uses mikasa-orchestration, mikasa-context-management and mikasa-release-verification as applicable. All roles use caveman for handoffs and ponytail for implementation or review. Load mikasa-debugging for failures and mikasa-git-workflow for isolated edits.

In the current Copilot SDK session, the task tool exposes generic subagent types rather than these named profile IDs. One-off tasks therefore use the host's generic agent with the exact existing TOML profile, task scope and mapped skill supplied in its prompt. This is the actual invocation method; TOML model/permission fields are not treated as Copilot controls or security isolation. Reusable `.github/agents/` definitions were not added because the current host supports bounded one-off delegation and has not verified native custom-agent discovery.
