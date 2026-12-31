# Installation and activation · 2026-12-31

The project started with no skills and no duplicate names were found in the available user and system catalogs. [Codex skills](https://developers.openai.com/codex/skills) are under .agents/skills. A fresh `codex debug prompt-input` showed all 28 project paths. Skill-creator quick_validate passed 28/28. Follow the [usage guide](SKILL_USAGE_GUIDE.md) for first use.

| Source | Pin | Installation and evidence |
|---|---|---|
| [Caveman](https://github.com/JuliusBrussee/caveman/tree/95227c7c981aa64e97c2398cb3d704e2612fe4b7/skills/caveman) | 95227c7c981aa64e97c2398cb3d704e2612fe4b7 | Upstream SKILL.md unchanged. Explicitly loaded for concise pilot reporting. Exact commands, negative results and limits retained. |
| [Ponytail](https://github.com/DietrichGebert/ponytail/tree/c01848810e995f356b91dfcf5d1d24fa8c5dda67/skills/ponytail) | c01848810e995f356b91dfcf5d1d24fa8c5dda67 | Upstream body unchanged. Removed argument-hint from frontmatter to satisfy the installed validator. Explicitly applied during review and QA. Used standard library SQLite and focused test fixes. |
| [Headroom](https://github.com/headroomlabs-ai/headroom/tree/v0.46.0) | v0.46.0, af9f752c802aa9f249aa5be89e10f3f6bccb5623 | Project-local headroom-ai wheel installed, server diagnostic exercised, registration disabled. No automatic compression. |

Inspected pinned public Git trees without checkout or repository hook execution. Staged only reviewed text and notices. Used the bundled skill-installer validation and copy functions with project destinations. [Hashes](../../tools/skills.lock.json) cover upstream and installed bytes. [Licenses](SKILL_LICENSES.md) record attribution. No companion plugins, installers, executable helpers or hooks from either skill were installed.

The desktop pilot exercised mikasa-official-research, mikasa-testing and mikasa-code-review through explicit file reads. The remaining project workflows have metadata, links and discovery checks only unless independently exercised later. Automatic trigger quality and every host surface remain unverified. Start a new trusted-root session for the full updated catalog.

## Headroom diagnostic

The official wheel's headroom/ccr/mcp_server.py matched the v0.46.0 tag (Git blob 8fddac7d2ac6890a1b58b669d64c8e3928af0265). Inspected dependencies, telemetry switches, startup hooks and [MCP implementation](https://github.com/headroomlabs-ai/headroom/blob/v0.46.0/headroom/ccr/mcp_server.py). The upstream CLI offers `headroom mcp serve`. The [project launcher](../../tools/headroom_stdio.py) calls that server's stdio implementation using `HeadroomMCPServer(check_proxy=False)` to disable even proxy fallback. No global installer, hosted service, traffic interception or model proxy.

The project [Codex MCP](https://developers.openai.com/codex/mcp) entry allows only headroom_compress, headroom_retrieve and headroom_stats. The launcher requires isolated Python, skips site startup hooks, clears ambient credentials from the Python environment before third-party imports, disables beacon and telemetry, redirects writable state, uses stateless storage and denies common Python network and subprocess events. This is defense in depth, not an OS sandbox. Only use reviewed, non-sensitive inputs. No full native dependency security audit is claimed.

For a clean Windows x64 Python 3.11 checkout with the same reviewed package set, from the root use an empty ignored target. This restores 81 pinned binary distributions. No global packages are changed.

```powershell
uv --no-config pip install --target .local/headroom-packages --python (Get-Command python).Source --only-binary :all: --require-hashes -r tools/headroom.lock
python -O -B tools/test_headroom.py
```

**Result on this host.** Initialize, catalog, compress, retrieve and stats responded. Retrieval was byte-identical to the 77,490-byte synthetic JSON original. Headroom reported 22,148 estimated tokens before and after, router:noop. An additional plain log showed 15,094 before and after. No provider token reduction was measured. Other synthetic shapes produced `DLL load failed while importing _core: An Application Control policy has blocked this file.` The final diagnostic deliberately exits 1 on no reduction. Windows policy is unchanged. Keep disabled until an approved compatible build demonstrably reduces input, preserves exact retrieval and passes independent review.

Use [MIKASA fold_log](../../tools/fold_log.py) for adjacent exact repeats only. A synthetic 18,432-byte stream displayed in 62 bytes with its distinct line preserved. This is a byte count, not token savings. Keep raw logs independently and use the original for diagnosis. The fallback never rewrites source content. See [context rules](../development/CONTEXT_STRATEGY.md).
