# Next task · Device interactive tests, 4B benchmarks & private mTLS link

Current branch: `mikasa/development` (synced with `origin/mikasa/development`).

**Verified baseline:** `204+` Python checks pass (+ `12` priority queue + `4` orchestrator), **`19/19` Android JVM tests** (`mikasa_security` PASS), **`DEVICE_VERIFIED` OnePlus 12 `CPH2573` offline base slice** (StrongBox EC P-256 key `5a51:b988:2b34:3405`, `emergencyStopped` surviving `am force-stop` & upgrade, `Authenticated Manual Resume` live), `M0-01`/`M0-02` verified, **`6/9` model candidates measured** (`gemma3:1b` skipped per owner), Linux CI green (incl. `sqlcipher3` + `cryptography`).

## Immediate next actions

1. **Interactive OnePlus 12 smoke checks (already installed on `28f3c58a`):**
   - Tap `Authenticated Manual Resume` (verify cancel stays stopped; biometric/PIN success clears stop & persists inactive).
   - Tap `Test Offline Alarm (Clock Handoff)` (confirm `com.oneplus.deskclock` opens with `skipUi=false`).
   - Test runtime mic/notif grants, reboot alarm rescheduling, and wire live mTLS pairing (StrongBox EC P-256 + `MtlsDeviceAuthAdapter`).
2. **Finish remaining M0-04 / M0-05 benchmarks (`FreeRAM_GiB = 5.06`):**
   - Benchmark the `2` remaining Apache-2.0 4B candidates (`qwen3:4b-instruct-2507`, `qwen3.5:4b`) for real VRAM/offload split on RTX 3050 4 GB.
   - Run 20-minute thermal stability check on `qwen3.5:2b-q4_K_M` (vision leader) and `qwen3:1.7b` (text leader).
3. **Owner-dependent gates:**
   - Live Oracle Always Free Mumbai (`ap-mumbai-1`, 2 OCPU / 12 GB RAM, no PAYG hard cap) Console eligibility/capacity check before provisioning anything from `ops/oci/DEPLOYMENT_TEMPLATE.md`.
   - Keep paid services disabled (`₹0` default, max `50,000` paise).
