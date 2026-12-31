# Traceability

F01–F35 retain the acceptance examples and priority from §02. Rows record actual synthetic/local module evidence honestly. **No row is claimed production-verified on physical hardware yet.**

| Feature | Priority | Observable acceptance | Gate | Evidence |
|---|---|---|---|---|
| F01 Conversation | P1 | Answer a follow-up using the correct prior subject. | M2 | Synthetic core: `brain/router.py`, `brain/inference.py`, `brain/memory.py` (`WorkingBuffer`). Live conversation eval pending. |
| F02 Voice | P1 | Speak naturally in Gujarati, Hindi and English, accept interruptions and preserve names. | M2 | Contract only: `brain/perception.py` (`SpeechTurnState`, zero voice authority). Local STT/TTS hardware pending. |
| F03 Live screen | P1 | Explain the selected app during an authorized session and stop on revocation. | M3 | Contract only: `brain/perception.py` (`ExcludedAppGuard`, `VolatileFrameBuffer`), `apps/android/PermissionState.kt`. Live capture pending. |
| F04 Android | P1 | Navigate a supported app, check each transition and stop on unexpected UI. | M3 | **`DEVICE_VERIFIED` (offline base slice on OnePlus 12 `CPH2573`, Android 17 / API 37):** installed/launched `com.mikasa.client` (`targetSdk=34`, `18/18` JVM tests), generated real **StrongBox** EC P-256 key (`5a51:b988:2b34:3405`), proved `emergencyStopped` survives `am force-stop`. Live app navigation / mTLS / Clock handoff tap pending. |
| F05 Windows control | P2 | In an unlocked user session, operate an approved control and verify its value. | P2 | Partial: `apps/windows/monitor.py` (read-only telemetry + allowlisted resolver verified). UI automation pending. |
| F06 Browser | P1 | Read the selected tab after a gesture. Show the source before acting. | M5 | Local MV3 extension: `apps/extension/` (`10/10` JS checks OK). Live browser E2E pending. |
| F07 Research | P1 | Return dated source links, competing claims and an uncertainty label. | M5 | Mock-verified: `brain/integrations.py` (`MockResearchConnector`, SSRF-safe). Live connector pending. |
| F08 Coding | P2 | Explain selected local code without exporting it. | P2 | Local-tested: `brain/assistant_tools.py` (`explain_local_python`, AST-only, zero export). |
| F09 Debugging | P2 | Explain a supplied failure without autonomously preparing patches. | P2 | Local-tested: `brain/assistant_tools.py` (`explain_traceback`, dir-redacted, no patch generation). |
| F10 Files | P1 | Find an authorized document. Require approval for every file mutation. | M5 | Policy/contract: `brain/policy.py` (`FILE_MUTATION` -> `ASK`), `brain/registry.py` (`file.read`/`file.write`/`file.upload` synthetic). Real FS adapter pending. |
| F11 PDF | P2 | Cite a page and distinguish OCR from embedded text. | P2 | Local-tested: `brain/assistant_tools.py` (`extract_pdf_citations`, `pypdf`) + `brain/perception.py`. OCR engine wiring pending. |
| F12 Office | P2 | Preview a spreadsheet or document change before saving. | P2 | Local-tested: `brain/assistant_tools.py` (`preview_document_change`, unified diff + SHA-256, `saved=False`). |
| F13 Email | P1 | Draft locally and bind send approval to exact recipient, subject, text and attachments. | M5 | Mock-verified: `brain/integrations.py` (`MockMailAdapter` SHA-256 digest binding). Live provider pending. |
| F14 Calendar | P1 | Register alarm and reminder offline, show exact time and sync status. | M2 | Synthetic vertical slice: `tests/test_vertical_slice.py`, `brain/router.py`, `apps/android/OfflineAlarmManager.kt` (Clock handoff). Real device pending. |
| F15 WhatsApp | P1 | Match an approved office notification once, prepare a reply and expose delivery state. | M3 | Mock-verified: `brain/integrations.py` (`MockMessagingAdapter`, personal WhatsApp `preview_only`). Live listener pending. |
| F16 Notifications | P1 | Deduplicate updates and exclude authentication or banking content. | M3 | Local-tested: `brain/perception.py` (`NotificationDeduplicator`, EN/HI/GU OTP/bank drops). Live device pending. |
| F17 App launch | P1 | Resolve a known app name to an allowlisted package. | M2 | Verified pure resolver: `apps/windows/monitor.py` (`resolve_app_launch`, QA PASS). Actual launch execution pending. |
| F18 Monitoring | P1 | Display CPU, battery, free memory, GPU and last heartbeat when available. | M4 | Verified live Dell probe: `apps/windows/monitor.py` (QA PASS) + `apps/dashboard/` (static/security PASS). Cross-device stream pending. |
| F19 Terminal | P2 | Show exact command, arguments, working directory, timeout and one-time approval. | P2 | Local-tested: `brain/assistant_tools.py` (`build_terminal_preview`, `executed=False`) + `brain/policy.py` (`ASK`). |
| F20 Knowledge | P1 | Retrieve a fact, show provenance, correct it and remove derived results. | M6 | Verified synthetic SQLite: `brain/memory.py` + `migrations/0006` (Gujarati FTS5, `supersedes`, revocation, tombstone replay; Reviewer PASS). SQLCipher pending. |
| F21 Learning | P1 | Resume an interrupted nightly item without creating a duplicate. | M6 | Verified isolated module: `brain/learning.py` (AST isolation, fingerprint dedup, `MAX_ATTEMPTS=3`; QA + Security PASS). Live nightly loop pending. |
| F22 Feedback | P1 | Link each finding to observable evidence and a regression test. | M6 | Verified local ledger: `brain/learning.py` (exact 10-field `feedback` table; QA + Security PASS). |
| F23 Cross-device | P1 | Locate a Dell file from the phone over the private network and report offline state truthfully. | M4 | Pairing contract: `brain/pairing.py` + `brain/api.py` + `apps/android/MikasaApiClient.kt`. Real mTLS/Tailscale pairing pending. |
| F24 Proactive | P1 | Suggest a due action once, respect quiet hours and support dismissal. | M6 | Local-tested: `brain/tools_local.py` (`ProactiveSuggester`, `Asia/Kolkata` quiet hours). Scheduler wiring pending. |
| F25 Scheduling | P1 | Persist a recurrence across reboot and suppress double firing. | M2 | Local contract: `apps/android/OfflineAlarmManager.kt` (`scheduleId:revision:utcMs`) + `brain/scheduler.py`. Real reboot test pending. |
| F26 Camera | P1 | Describe an explicitly captured object locally. Never start unattended capture. | M6 | Contract tested: `brain/media_guards.py` (`CameraCaptureGuard`, explicit foreground unlocked local-only single-shot permit; Security PASS). Hardware capture pending. |
| F27 Image creation | P2 | Preview approved content, identify cost and request file-save approval. | P2 | Contract tested: `brain/media_guards.py` (`build_image_preview`, `verify_image_save_approval`, ₹0 default, SHA-256 approval; Security PASS). Generator backend pending. |
| F28 Data analysis | P1 | Compute totals with deterministic local code and reconcile row count. | M6 | Local-tested: `brain/tools_local.py` (`analyze_csv_column`, exact Decimal + reconciliation). |
| F29 GitHub | P2 | Read selected issues or commits. No automatic production changes. | P2 | Mock-verified: `brain/integrations.py` (`MockGitHubReadOnlyAdapter`, zero write methods). Live token integration pending. |
| F30 Smart home | P2 | Implement one low-risk device action with positive state readback. | P2 | Mock-verified: `brain/assistant_tools.py` (`MockSmartHomeAdapter`, lights/fans only, readback check). Hardware integration pending. |
| F31 Finance | P1 | Summarize locally supplied entries. No banking screen capture or transactions. | M6 | Local-tested: `brain/tools_local.py` (`summarize_finance_entries`, paise-exact). |
| F32 Planning | P1 | Propose a day plan and flag overlaps. | M6 | Local-tested: `brain/tools_local.py` (`plan_day_schedule`). |
| F33 Education | P1 | Explain a topic, quiz the user and retain approved progress. | M6 | Local-tested: `brain/tools_local.py` (`grade_quiz`). Progress persistence pending. |
| F34 Workflow creation | P1 | Extract a versioned sequence of allowed operations and preview before activation. | M6 | Local-tested: `brain/tools_local.py` (`extract_workflow_draft`, policy-checked, inactive). |
| F35 Offline | P1 | Keep alarms, notes, basic commands and locally available memory usable without WAN. | M2 | **`INTEGRATION_TESTED` / partial `DEVICE_VERIFIED`:** live OnePlus 12 offline app launch + StrongBox key + force-stop persistent emergency stop verified; Dell `brain/cli.py ask` + vertical slice pass without WAN. Full offline alarm/reboot test pending. |

## Engineering controls

| ID | Scope | Evidence or status |
|---|---|---|
| B01–B04 | Inventory, orchestration, profiles, limits | [Setup](docs/agents/AGENT_SETUP_REPORT.md) + [Antigravity report](docs/agents/ANTIGRAVITY_COMPATIBILITY_REPORT.md) |
| B05–B07 | External tools, skills and inventory | [Installation and limits](docs/skills/SKILL_INSTALLATION_REPORT.md) |
| B08–B12 | Workflow, handoffs, registry, context and persistent files | [Workflow](docs/agents/AGENT_WORKFLOW.md) |
| B13 | Security, privacy and budget | [Policy](SECURITY.md), [Threat model](docs/threats/THREAT_MODEL.md), [ADR 0001](docs/adr/0001-control-plane-and-storage.md), [Runbook](docs/runbooks/INCIDENT_AND_RECOVERY.md) |
| B14–B15 | Validation, pilot and handover | [Pilot](docs/development/PILOT.md) and [status](PROJECT_STATUS.md) |
| M0-HW | Windows inventory, compatibility and budgets, §§03–05 | Verified as inventory only; live probe in `apps/windows/monitor.py`. See [measured summary](BENCHMARK_RESULTS.md). |
| M0-PHONE | Android permissions and offline voices, §§09–10 | Blocked pending authorized OnePlus 12 access and Android SDK/Gradle toolchain. |
| M0-MODEL | CPU and GPU measurement and selection, §§05,16 | Partial: `Qwen2.5-0.5B-Instruct` & `qwen3.5:2b-q4_K_M` measured via `ollama 0.40.26`; 7 candidates + concurrency/thermals open. |
| SEC | Authorization, revocation, ₹0, recovery and privacy, §§03,15,17 | Synthetic core & pairing contracts verified; SQLCipher, real mTLS/2FA, and paid-route owner approval remain open. |
| EVAL | Quality, performance and independent evidence, §§13,16,18 | `brain/learning.py` + `tests/` (`173+` tests green on GitHub Actions CI). Live device/model eval sets pending. |
