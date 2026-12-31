# Next task · On-device completion, Apache-2.0 vision benchmarks & mTLS link

Current branch: `mikasa/development` (synced with `origin/mikasa/development`).

**Verified baseline:** `204+` Python checks pass (+ `12` priority queue + `4` orchestrator), **`18/18` Android JVM tests** (`mikasa_security` PASS), **`DEVICE_VERIFIED` OnePlus 12 `CPH2573` offline base slice** (StrongBox EC P-256 key `5a51:b988:2b34:3405` + `emergencyStopped` surviving `am force-stop`), `M0-01`/`M0-02` verified, Linux CI green (incl. `sqlcipher3` + `cryptography`).

## Immediate next actions

1. **Benchmark remaining Apache-2.0 candidates (`gemma3:1b` skipped per owner):**
   - Finish `qwen3.5:0.8b` (native vision + 12 multilingual cases + synthetic image encode VRAM peak).
   - Benchmark `qwen2.5:1.5b-instruct-q4_K_M`, `qwen3:1.7b`, `qwen3:4b-instruct-2507-q4_K_M`, and `qwen3.5:4b` (measuring actual GPU vs partial CPU offload).
2. **Complete OnePlus 12 ↔ Dell integration (offline slice already verified):**
   - Add owner-approved `Clock` handoff confirmation, runtime mic/notification test, reboot alarm rescheduling, and opt-in `MediaProjection` / `NotificationListener` / local voice modules.
   - Wire authenticated local private-network mTLS transport (reusing StrongBox EC P-256 key + `MtlsDeviceAuthAdapter`).
3. **Owner-dependent gates:**
   - Live Oracle Always Free Mumbai (`ap-mumbai-1`, 2 OCPU / 12 GB RAM) Console eligibility/capacity check before provisioning anything from `ops/oci/DEPLOYMENT_TEMPLATE.md`.
   - Keep paid services disabled (`₹0` default, max `50,000` paise; PAYG has no hard cap on OCI).
