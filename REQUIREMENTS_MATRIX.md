# Traceability

F01–F35 retain the acceptance examples and priority from §02. The gate is the proposed first validation point. For each row replace Pending with an evidence link and tested revision only after independent verification.

| Feature | Priority | Observable acceptance | Gate | Evidence |
|---|---|---|---|---|
| F01 Conversation | P1 | Answer a follow-up using the correct prior subject. | M2 | Pending |
| F02 Voice | P1 | Speak naturally in Gujarati, Hindi and English, accept interruptions and preserve names. | M2 | Pending |
| F03 Live screen | P1 | Explain the selected app during an authorized session and stop on revocation. | M3 | Pending |
| F04 Android | P1 | Navigate a supported app, check each transition and stop on unexpected UI. | M3 | Pending |
| F05 Windows control | P2 | In an unlocked user session, operate an approved control and verify its value. | P2 | Pending |
| F06 Browser | P1 | Read the selected tab after a gesture. Show the source before acting. | M5 | Pending |
| F07 Research | P1 | Return dated source links, competing claims and an uncertainty label. | M5 | Pending |
| F08 Coding | P2 | Explain selected local code without exporting it. | P2 | Pending |
| F09 Debugging | P2 | Explain a supplied failure without autonomously preparing patches. | P2 | Pending |
| F10 Files | P1 | Find an authorized document. Require approval for every file mutation. | M5 | Pending |
| F11 PDF | P2 | Cite a page and distinguish OCR from embedded text. | P2 | Pending |
| F12 Office | P2 | Preview a spreadsheet or document change before saving. | P2 | Pending |
| F13 Email | P1 | Draft locally and bind send approval to exact recipient, subject, text and attachments. | M5 | Pending |
| F14 Calendar | P1 | Register alarm and reminder offline, show exact time and sync status. | M2 | Pending |
| F15 WhatsApp | P1 | Match an approved office notification once, prepare a reply and expose delivery state. | M3 | Pending |
| F16 Notifications | P1 | Deduplicate updates and exclude authentication or banking content. | M3 | Pending |
| F17 App launch | P1 | Resolve a known app name to an allowlisted package. | M2 | Pending |
| F18 Monitoring | P1 | Display CPU, battery, free memory, GPU and last heartbeat when available. | M4 | Pending |
| F19 Terminal | P2 | Show exact command, arguments, working directory, timeout and one-time approval. | P2 | Pending |
| F20 Knowledge | P1 | Retrieve a fact, show provenance, correct it and remove derived results. | M6 | Pending |
| F21 Learning | P1 | Resume an interrupted nightly item without creating a duplicate. | M6 | Pending |
| F22 Feedback | P1 | Link each finding to observable evidence and a regression test. | M6 | Pending |
| F23 Cross-device | P1 | Locate a Dell file from the phone over the private network and report offline state truthfully. | M4 | Pending |
| F24 Proactive | P1 | Suggest a due action once, respect quiet hours and support dismissal. | M6 | Pending |
| F25 Scheduling | P1 | Persist a recurrence across reboot and suppress double firing. | M2 | Pending |
| F26 Camera | P1 | Describe an explicitly captured object locally. Never start unattended capture. | M6 | Pending |
| F27 Image creation | P2 | Preview approved content, identify cost and request file-save approval. | P2 | Pending |
| F28 Data analysis | P1 | Compute totals with deterministic local code and reconcile row count. | M6 | Pending |
| F29 GitHub | P2 | Read selected issues or commits. No automatic production changes. | P2 | Pending |
| F30 Smart home | P2 | Implement one low-risk device action with positive state readback. | P2 | Pending |
| F31 Finance | P1 | Summarize locally supplied entries. No banking screen capture or transactions. | M6 | Pending |
| F32 Planning | P1 | Propose a day plan and flag overlaps. | M6 | Pending |
| F33 Education | P1 | Explain a topic, quiz the user and retain approved progress. | M6 | Pending |
| F34 Workflow creation | P1 | Extract a versioned sequence of allowed operations and preview before activation. | M6 | Pending |
| F35 Offline | P1 | Keep alarms, notes, basic commands and locally available memory usable without WAN. | M2 | Pending |

## Engineering controls

| ID | Scope | Evidence or status |
|---|---|---|
| B01–B04 | Inventory, orchestration, profiles, limits | [Setup](docs/agents/AGENT_SETUP_REPORT.md) |
| B05–B07 | External tools, skills and inventory | [Installation and limits](docs/skills/SKILL_INSTALLATION_REPORT.md) |
| B08–B12 | Workflow, handoffs, registry, context and persistent files | [Workflow](docs/agents/AGENT_WORKFLOW.md) |
| B13 | Security, privacy and budget | [Policy](SECURITY.md), runtime gates pending |
| B14–B15 | Validation, pilot and handover | [Pilot](docs/development/PILOT.md) and [status](PROJECT_STATUS.md) |
| M0-HW | Windows inventory, compatibility and budgets, §§03–05 | Verified as inventory only; model launch readiness blocked by RAM margin. See [measured M0-01 summary](BENCHMARK_RESULTS.md). |
| M0-PHONE | Android permissions and offline voices, §§09–10 | Pending |
| M0-MODEL | CPU and GPU measurement and selection, §§05,16 | Pending |
| SEC | Authorization, revocation, ₹0, recovery and privacy, §§03,15,17 | Required throughout, pending implementation |
| EVAL | Quality, performance and independent evidence, §§13,16,18 | Required throughout, pending implementation |
