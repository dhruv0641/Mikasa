# Milestone gates

Reference §18 estimates at six focused hours per day. Days are planning ranges. M0 has not started. M0–M2 form the MVP. P2 follows the full personal release. Each stage depends on the prior gate.

| Milestone | Days | Exit evidence |
|---|---|---|
| M0 · Evidence | 3–5 | Inventory, source manifest, baseline CPU/GPU benchmarks, offline voices and Android permission feasibility recorded. Inventory and source manifest are verified; hardware/device execution gates remain open. |
| M1 · Private core | 5–8 | Policy, fake tools, durable states, stop, replay tests and ₹0 default verified. |
| M2 · Phone MVP | 8–14 | Voice, local note, exact alarm or explicit handoff, reminder, mixed-language correction and offline restart. |
| M3 · Screen and notifications | 7–12 | Consent, selected-app observation, OCR, local office draft and hidden-notification fallback. |
| M4 · Paired services | 8–12 | Private dashboard, Dell inference, cross-device cancellation, sanitized cloud fallback and network outage test. |
| M5 · Integrations | 12–20 | Browser, email, files, calendar, public research, approved communication and app-level verification. |
| M6 · Learning and P1 coverage | 12–20 | Memory deletion, nightly queue, daily feedback, camera, education, planning, finance and data analysis. All P1 rows traced. |
| M7 · Production hardening | 10–18 | Fault injection, identity revocation, restore, sustained load, privacy review and release checklist. |
| M8 · P2 advanced capabilities | 12–22 | Optional owner-prioritized P2 features verified separately after P1: F05 Windows UI control, F08 local code explanation, F09 debugging explanation, F11 PDF page citation/OCR distinction, F12 Office change preview, F19 approval-gated terminal, F27 image creation preview/cost, F29 GitHub read-only inspection, F30 smart-home action with positive readback. |
| M9 · Controlled model experiments | 5–12 | Separate owner-approved offline experiments only (never automatic production promotion): baseline vs candidate LoRA/RAG/prompt comparisons, multilingual regression gates, provenance/rights verification, rollback proof, and explicit sign-off per `reference/kit/MIKASA.md` §14. |

M8 and M9 do not block the core P1 personal release (M0–M7), but are required to close all 35 rows of `REQUIREMENTS_MATRIX.md` and any approved model-improvement cycle. Reassess blocked device and service capabilities at each gate. A draft cannot satisfy a delivery requirement. Never trade security for coverage.
