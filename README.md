# MIKASA · Engineering workspace

Local-first personal assistant for a Dell and OnePlus. This bootstrap supplies the development environment, original engineering reference and synthetic checks. There is no runnable assistant yet.

Start with [status](PROJECT_STATUS.md), [current task](NEXT_TASK.md), [security](SECURITY.md) and the [setup report](docs/agents/AGENT_SETUP_REPORT.md). Open the trusted repository root in a fresh Codex session for project roles. Keep the existing permission profile.

## Reproduce the checks

From the repository root in PowerShell with Python 3.11+ and PyYAML, run

```powershell
python -B tools/verify_bootstrap.py
python -B -m unittest discover -s reference/kit/tests -v
python -B -m unittest discover -s tools -p test_verify_bootstrap.py -v
python -B -m unittest discover -s tests -v
git status --short --branch
```

The bootstrap checker uses Codex validation when the Codex CLI passes a bounded `codex --version` probe; otherwise it validates the Copilot instructions and byte-identical `.github/skills/` mirrors. Copilot custom-agent discovery is not established by that static check. Use `--host codex` or `--host copilot` to select explicitly. The kit tests use disposable SQLite and a synthetic loopback stream; the root tests exercise the local M1 budget migration and ledger with synthetic SQLite. For the separately gated Headroom diagnostic and local fallback see [installation](docs/skills/SKILL_INSTALLATION_REPORT.md).

## Navigate

- [Standalone HTML](MIKASA_Engineering_Reference.html), [original ZIP](MIKASA_Engineering_Kit.zip), [extracted reference](reference/kit/MIKASA.md) and [kit guide](reference/kit/README.md)
- [Context](PROJECT_CONTEXT.md), [architecture](ARCHITECTURE.md), [decisions](DECISIONS.md), [roadmap](MASTER_ROADMAP.md), [plan](IMPLEMENTATION_PLAN.md) and [requirements](REQUIREMENTS_MATRIX.md)
- [Agent registry](docs/agents/AGENT_REGISTRY.md), [responsibilities](docs/agents/AGENT_RESPONSIBILITIES.md), [skills](docs/skills/SKILLS_REGISTRY.md), [mapping](docs/agents/AGENT_SKILL_MATRIX.md) and [workflow](docs/agents/AGENT_WORKFLOW.md)
- [Task ledger](docs/development/TASK_REGISTRY.md), [tools](docs/development/TOOL_INVENTORY.md), [gates](docs/development/QUALITY_GATES.md), [issues](KNOWN_ISSUES.md), [benchmarks](BENCHMARK_RESULTS.md) and [changes](CHANGELOG.md)
