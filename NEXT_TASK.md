# M0-02 · Model artifact and runtime research

**IN_PROGRESS — mikasa_researcher.** Verify primary-source runtime/build compatibility, candidate revisions, licenses and artifact identities before any download or inference. Read MIKASA §§05,16,19 and the [kit guide](reference/kit/README.md). Research is public-source only; no paid calls, downloads, installs or model processes.

M0-01's independent inventory gate is complete. Its redacted summary is in [benchmark results](BENCHMARK_RESULTS.md). The intended Dell is confirmed, but measured free RAM (3.1 GiB idle / 4.6 GiB during routine development) is below the proposed 7 GiB launch margin, and thermal telemetry is unknown. Do not start a model or CPU/GPU benchmark until M0-02 identities are reviewed and M0-04's resource gate is satisfied.

M0-03 remains blocked until authorized physical OnePlus access is available. M0-04 waits on M0-01 and M0-02; M0-05 is the exclusive GPU task after M0-04. M0-01 inventory evidence and the M0-02 handoff are recorded in the [task ledger](docs/development/TASK_REGISTRY.md). Continue ready M1 foundation tasks only when their explicit prerequisites are met; do not claim M0 sign-off while required phone/model gates are unresolved.
