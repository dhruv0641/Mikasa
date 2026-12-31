# Oracle Always Free Pre-Provisioning Checklist (M4 · Mumbai)

**Status:** NOT PROVISIONED. Zero OCI resources created or authorized in this repository.

## Mandatory eligibility & cost gates (owner-executed)

Before creating any OCI instance in Mumbai (`ap-mumbai-1`):

1. **Single-account verification:** Confirm exactly **one** authorized Oracle account exists (no pooling, no multi-account scaling).
2. **Always Free eligibility:** Confirm Ampere A1 shape eligibility and current total regional free-tier limits (RAM, OCPU, boot volume, outbound bandwidth) directly in the Oracle Cloud Console. Do **not** assume 12 GB ARM RAM is available without live capacity check.
3. **No automatic upgrades:** Verify the account stays on Always Free / no automatic PAYG upgrade or auto-recharge is enabled.
4. **Hard budget ceiling:** MIKASA default operating cost is **₹0/month** (`0` paise). Any paid service requires explicit Dell-owner approval up to **₹500/month** (`50,000` paise) with provider-side limits and billing alerts at `50%`, `80%`, and `95%`.
5. **Strict privacy boundary (`SECURITY.md`):**
   - OCI may receive **eligible public jobs and anonymous IDs only**.
   - Never expose SSH password auth, public dashboards, databases, or inference endpoints.
   - Never store personal memory, raw audio, raw screenshots, contacts, cookies, DOM dumps, embeddings, or provider API keys on OCI.
6. **Recovery prerequisite:** Confirm encrypted offline backup restore test passes locally before syncing any public job state.
