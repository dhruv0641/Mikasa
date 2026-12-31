# Next task · Live device integration, mTLS transport & benchmarks

Current branch: `mikasa/development` (synced with `origin/mikasa/development`).

**Verified baseline:** `204` Python checks pass (`192` root + `5` kit + `7` bootstrap), `9/9` Android JVM tests (+ debug APK compiled), `46` JS checks (`36` dashboard + `10` extension). `M0-01`/`M0-02` inventory/manifest remain verified, all `35/35` requirements are traced to local code/contracts/mocks/scaffolds, and independent `mikasa_qa` Batch 2 + `mikasa_security` delta re-verification completed.

## Immediate next actions

1. **Wire production transport & encrypted snapshot wrappers:**
   - Implement mTLS + DPAPI-wrapped cert/key `AuthPort` adapter using `brain/crypto_vault.py` (keeping `SyntheticLocalAuthAdapter` disabled by default).
   - Add AES-256-GCM encrypted snapshot/restore wrapper (`create_encrypted_snapshot` / `verify_and_restore_encrypted`) in `ops/backup_restore.py` using `brain/crypto_vault.py` + `WindowsDpapiKeystore`.
2. **Android concrete components (no device needed yet):**
   - Wire `MainActivity`, `BootCompletedReceiver`, `AlarmTriggerReceiver`, Android Keystore mTLS provider, and Gradle wrapper (`gradlew`) in `apps/android/`.
3. **Owner-dependent & hardware-dependent gates:**
   - `M0-03`: Connect authorized OnePlus 12 (Android 17 / OxygenOS) for live device verification (revocation, lock, Doze, reboot, offline exact alarm + Clock handoff, emergency stop).
   - `M0-04`/`M0-05`: Re-check RAM headroom (`>= 4.0 GiB` free for 2B; last measured `3.51 GiB`) and benchmark remaining candidates (`Qwen3-0.6B`, `Qwen3.5-0.8B`, `Gemma 3 1B`, `Qwen2.5-1.5B`, `Qwen3-1.7B`, `Qwen3-4B`, `Qwen3.5-4B`), vision projectors, 4-client concurrency, and 20-minute thermal stability via Windows-allowed `ollama 0.40.26`.
   - Verify live Oracle Always Free Mumbai A1 eligibility before provisioning anything from `ops/oci/DEPLOYMENT_TEMPLATE.md`.
   - Keep paid services disabled (`₹0` default, max `50,000` paise) pending explicit owner approval and provider-side caps.
