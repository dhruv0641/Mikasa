# Effective permissions

Parent turn authority applies to every specialist. Researcher and reviewer must remain read-only. Review work by security is also read-only. These are conduct rules. They grant no independent sandbox. No project override for approval, sandbox, provider, trust or credential access. The disabled Headroom registration is project-wide. Do not enable it until the reduction and recovery gates pass. See [OpenAI subagents](https://developers.openai.com/codex/subagents).

The current desktop session has unrestricted filesystem/network capability and approval policy never. This is a high-impact environment. Honor [security](../../SECURITY.md) even when the host permits more. Use named scopes and synthetic data. Ask the orchestrator before broadening scope. Request owner authorization for external sends, charges, public pushes, account changes or deployment. Stop on privilege drift or suspected exposure. Avoid reading personal configuration values, tokens or unrelated sessions.

Developers own only the intersection of a [role scope](AGENT_RESPONSIBILITIES.md) and its task. All shared contracts, root documents, configuration and the registry require orchestrator coordination. No subordinate may spawn children or alter these rules.
