# Oracle Always Free Pre-Provisioning Checklist (M4 · Mumbai)

**Status:** NOT PROVISIONED. Zero OCI resources created or authorized in this repository.

## Mandatory eligibility & cost gates (owner-executed)

Before creating any OCI instance in Mumbai (`ap-mumbai-1`):

1. **Single-account verification:** Confirm exactly **one** authorized Oracle account exists (no pooling, no multi-account scaling).
2. **Always Free eligibility (`mikasa_researcher` verified 2026-12-31):**
   - Current Ampere A1 (`VM.Standard.A1.Flex`) limit is **2 OCPUs / 12 GB RAM total** (`1,500 OCPU-hr + 9,000 GB-hr / month`; halved from legacy 4/24).
   - Shared boot + block storage: **200 GB total** (`50 GB` min boot volume); outbound egress: **10 TB / month**.
   - **Idle reclamation:** Always Free compute may be reclaimed if continuously for **7 days** CPU p95 `< 20%`, network `< 20%`, AND memory `< 20%`. Never run fake load.
   - `ap-mumbai-1` frequently reports `Out of host capacity` for Always Free A1 shapes. Confirm live home region (`ap-mumbai-1`), card check (no prepaid/virtual cards), and live capacity directly in Oracle Cloud Console.
3. **No automatic upgrades (CRITICAL):** Verify the account stays on **Always Free**. On PAYG, **there is NO hard spending cap** — OCI Budgets send **soft email alerts only** and do not stop billable resources.
4. **Hard budget ceiling:** MIKASA default operating cost is **₹0/month** (`0` paise). Any paid service requires explicit Dell-owner approval up to **₹500/month** (`50,000` paise) with provider-side limits and billing alerts at `50%`, `80%`, and `95%`.
5. **Strict privacy boundary (`SECURITY.md`):**
   - OCI may receive **eligible public jobs and anonymous IDs only**.
   - Never expose SSH password auth, public dashboards, databases, or inference endpoints.
   - Never store personal memory, raw audio, raw screenshots, contacts, cookies, DOM dumps, embeddings, or provider API keys on OCI.
6. **Recovery prerequisite:** Confirm encrypted offline backup restore test passes locally before syncing any public job state.
