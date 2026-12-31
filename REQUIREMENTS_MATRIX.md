# Traceability

F01–F35 retain the acceptance examples and priority from §02. Every row carries an explicit status (`NOT_STARTED`, `SCAFFOLDED`, `IMPLEMENTED`, `UNIT_TESTED`, `INTEGRATION_TESTED`, `DEVICE_VERIFIED`, `PRODUCTION_READY`). **Zero rows are claimed `PRODUCTION_READY`.**

| Feature | Priority | Status | Observable acceptance | Gate | Evidence |
|---|---|---|---|---|---|
| F01 Conversation | P1 | `INTEGRATION_TESTED` | Answer a follow-up using the correct prior subject. | M2 | `brain/router.py`, `brain/orchestrator.py` (live EN/HI/GU GPU answers verified on RTX 3050 `qwen3.5:2b`), `brain/memory.py`. |
| F02 Voice | P1 | `UNIT_TESTED` | Speak naturally in Gujarati, Hindi and English, accept interruptions and preserve names. | M2 | `brain/perception.py` (`SpeechTurnState`, zero voice authority). Local STT/TTS hardware pending. |
| F03 Live screen | P1 | `UNIT_TESTED` | Explain the selected app during an authorized session and stop on revocation. | M3 | `brain/perception.py` (`ExcludedAppGuard`, `VolatileFrameBuffer`, `Cf` strip), `PermissionState.kt`. Live capture pending. |
| F04 Android | P1 | `DEVICE_VERIFIED` | Navigate a supported app, check each transition and stop on unexpected UI. | M3 | Offline base slice **`DEVICE_VERIFIED` on OnePlus 12 `CPH2573` (API 37)**: StrongBox EC P-256 key (`5a51:b988:2b34:3405`), `emergencyStopped` survives `am force-stop` & APK upgrade, `Authenticated Manual Resume` button live (`19/19` JVM tests, `mikasa_security` PASS). App navigation / mTLS pending. |
| F05 Windows control | P2 | `UNIT_TESTED` | In an unlocked user session, operate an approved control and verify its value. | P2 | `apps/windows/monitor.py` (read-only telemetry + allowlisted resolver verified). UI automation pending. |
| F06 Browser | P1 | `UNIT_TESTED` | Read the selected tab after a gesture. Show the source before acting. | M5 | `apps/extension/` MV3 (`10/10` JS checks, `mikasa_security` PASS). Live browser E2E pending. |
| F07 Research | P1 | `UNIT_TESTED` | Return dated source links, competing claims and an uncertainty label. | M5 | `brain/integrations.py` (`MockResearchConnector`, SSRF-safe, `mikasa_security` PASS). Live connector pending. |
| F08 Coding | P2 | `UNIT_TESTED` | Explain selected local code without exporting it. | P2 | `brain/assistant_tools.py` (`explain_local_python`, AST-only, zero export, `mikasa_security` PASS). |
| F09 Debugging | P2 | `UNIT_TESTED` | Explain a supplied failure without autonomously preparing patches. | P2 | `brain/assistant_tools.py` (`explain_traceback`, dir+secret redacted, no patch gen, `mikasa_security` PASS). |
| F10 Files | P1 | `UNIT_TESTED` | Find an authorized document. Require approval for every file mutation. | M5 | `brain/policy.py` (`FILE_MUTATION` -> `ASK`), `brain/registry.py` (`file.*` synthetic). Real FS adapter pending. |
| F11 PDF | P2 | `UNIT_TESTED` | Cite a page and distinguish OCR from embedded text. | P2 | `brain/assistant_tools.py` (`extract_pdf_citations`, byte/page/encrypted caps, `mikasa_security` PASS). OCR engine pending. |
| F12 Office | P2 | `UNIT_TESTED` | Preview a spreadsheet or document change before saving. | P2 | `brain/assistant_tools.py` (`preview_document_change`, unified diff + SHA-256, `saved=False`). |
| F13 Email | P1 | `UNIT_TESTED` | Draft locally and bind send approval to exact recipient, subject, text and attachments. | M5 | `brain/integrations.py` (`MockMailAdapter`, SHA-256 digest + single-use `approval_ref`, `mikasa_security` PASS). Live provider pending. |
| F14 Calendar | P1 | `INTEGRATION_TESTED` | Register alarm and reminder offline, show exact time and sync status. | M2 | `tests/test_vertical_slice.py`, `AndroidAlarmScheduler.kt` (`com.oneplus.deskclock` handoff + CE persistence, `19/19` JVM tests). Live Clock tap pending. |
| F15 WhatsApp | P1 | `UNIT_TESTED` | Match an approved office notification once, prepare a reply and expose delivery state. | M3 | `brain/integrations.py` (`MockMessagingAdapter`, personal WhatsApp `preview_only`, `mikasa_security` PASS). Live listener pending. |
| F16 Notifications | P1 | `UNIT_TESTED` | Deduplicate updates and exclude authentication or banking content. | M3 | `brain/perception.py` (`NotificationDeduplicator`, EN/HI/GU OTP/bank + `Cf` strip, `mikasa_security` PASS). Live listener pending. |
| F17 App launch | P1 | `INTEGRATION_TESTED` | Resolve a known app name to an allowlisted package. | M2 | `brain/orchestrator.py` + `apps/windows/monitor.py` (verified live `cli ask "Open calculator"` -> `0.54 ms`). Execution pending. |
| F18 Monitoring | P1 | `INTEGRATION_TESTED` | Display CPU, battery, free memory, GPU and last heartbeat when available. | M4 | Live Dell probe verified via `cli ask "Check battery and RAM"` (`1133 ms`), `apps/windows/monitor.py`, `apps/dashboard/` (headless Chromium verified). |
| F19 Terminal | P2 | `UNIT_TESTED` | Show exact command, arguments, working directory, timeout and one-time approval. | P2 | `brain/assistant_tools.py` (`build_terminal_preview`, joined-argv + LOLBin block, `executed=False`, `mikasa_security` PASS). |
| F20 Knowledge | P1 | `INTEGRATION_TESTED` | Retrieve a fact, show provenance, correct it and remove derived results. | M6 | `brain/memory.py` + `migrations/0006` + `brain/orchestrator.py` (`<untrusted_local_memory>` escaping); `sqlcipher3` + Gujarati FTS5 **PASS on Linux CI (`52963879868`)**. |
| F21 Learning | P1 | `UNIT_TESTED` | Resume an interrupted nightly item without creating a duplicate. | M6 | `brain/learning.py` (AST isolation, fingerprint dedup, `MAX_ATTEMPTS=3`, QA + Security PASS). Live nightly loop pending. |
| F22 Feedback | P1 | `UNIT_TESTED` | Link each finding to observable evidence and a regression test. | M6 | `brain/learning.py` (exact 10-field `feedback` table; QA + Security PASS). |
| F23 Cross-device | P1 | `UNIT_TESTED` | Locate a Dell file from the phone over the private network and report offline state truthfully. | M4 | `brain/pairing.py` + `brain/auth.py` (`MtlsDeviceAuthAdapter`) + `brain/crypto_vault.py` + `MikasaApiClient.kt`. Live mTLS transport pending. |
| F24 Proactive | P1 | `UNIT_TESTED` | Suggest a due action once, respect quiet hours and support dismissal. | M6 | `brain/tools_local.py` (`ProactiveSuggester`, `Asia/Kolkata` quiet hours). Scheduler wiring pending. |
| F25 Scheduling | P1 | `INTEGRATION_TESTED` | Persist a recurrence across reboot and suppress double firing. | M2 | `AndroidAlarmScheduler.kt` (`scheduleId:revision:utcMs` + CE persistence) + `brain/scheduler.py` + `brain/priority_queue.py`. Real reboot test pending. |
| F26 Camera | P1 | `UNIT_TESTED` | Describe an explicitly captured object locally. Never start unattended capture. | M6 | `brain/media_guards.py` (`CameraCaptureGuard`, explicit foreground local-only single-shot permit; Security PASS). Hardware capture pending. |
| F27 Image creation | P2 | `UNIT_TESTED` | Preview approved content, identify cost and request file-save approval. | P2 | `brain/media_guards.py` (`build_image_preview`, `verify_image_save_approval`, ₹0 default; Security PASS). Generator backend pending. |
| F28 Data analysis | P1 | `UNIT_TESTED` | Compute totals with deterministic local code and reconcile row count. | M6 | `brain/tools_local.py` (`analyze_csv_column`, exact Decimal + reconciliation). |
| F29 GitHub | P2 | `UNIT_TESTED` | Read selected issues or commits. No automatic production changes. | P2 | `brain/integrations.py` (`MockGitHubReadOnlyAdapter`, zero write methods, SHA regex). Live token pending. |
| F30 Smart home | P2 | `UNIT_TESTED` | Implement one low-risk device action with positive state readback. | P2 | `brain/assistant_tools.py` (`MockSmartHomeAdapter`, lights/fans only, readback check). Hardware pending. |
| F31 Finance | P1 | `UNIT_TESTED` | Summarize locally supplied entries. No banking screen capture or transactions. | M6 | `brain/tools_local.py` (`summarize_finance_entries`, paise-exact). |
| F32 Planning | P1 | `UNIT_TESTED` | Propose a day plan and flag overlaps. | M6 | `brain/tools_local.py` (`plan_day_schedule`). |
| F33 Education | P1 | `UNIT_TESTED` | Explain a topic, quiz the user and retain approved progress. | M6 | `brain/tools_local.py` (`grade_quiz`). Progress persistence pending. |
| F34 Workflow creation | P1 | `UNIT_TESTED` | Extract a versioned sequence of allowed operations and preview before activation. | M6 | `brain/tools_local.py` (`extract_workflow_draft`, policy-checked, inactive). |
| F35 Offline | P1 | `DEVICE_VERIFIED` | Keep alarms, notes, basic commands and locally available memory usable without WAN. | M2 | Partial **`DEVICE_VERIFIED` on OnePlus 12**: offline app launch + StrongBox key + force-stop persisted emergency stop; Dell `cli ask` + vertical slice offline. Full reboot/offline alarm test pending. |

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
