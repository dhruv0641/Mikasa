# Hardware and model results

## M0-01 · Windows readiness inventory

Independent QA accepted this as an inventory task; it is not model-readiness evidence. The owner confirmed the host is the intended Dell. The read-only probe succeeded for idle and routine-development snapshots after inspection of the script and execution policy.

| Observation | Idle snapshot | Routine-development snapshot |
|---|---:|---:|
| OS | Windows 11 Home Single Language, build 26300 | Same |
| CPU | Intel Core i5-12500H, 12 physical / 16 logical | Same |
| Total RAM | 15.7 GiB | 15.7 GiB |
| Available RAM | 3.1 GiB | 4.6 GiB |
| GPU / driver | RTX 3050 Laptop, 581.95 | Same |
| VRAM total / free | 4096 / 3964 MiB | 4096 / 3964 MiB |
| Fixed-disk free | 488.4 GiB aggregate | 488.4 GiB aggregate |
| Power | Balanced, AC online and charging | Same |
| Thermal telemetry | Unknown; no ACPI zones returned | Unknown |

The reference budget proposes 5 GiB incremental model RAM while retaining 2 GiB available, requiring at least 7 GiB free before launch. The observed snapshots are short by 3.9 and 2.4 GiB respectively. They exceed the 2 GiB absolute floor, but do not meet that proposed model budget. Current free VRAM exceeds the proposed 512 MiB margin by 3452 MiB; this does not prove a model fits. Aggregate free disk exceeds the proposed 25+5+10=40 GiB by 448.4 GiB, but volume placement is unknown. Four work threads remain a proposal. Routine repository activity was not a sustained-load test.

| Toolchain observation | Result | Not established |
|---|---|---|
| Python / Git | CPython 3.11.9 AMD64 / Git 2.55.0 | Application dependency compatibility |
| Windows C++ tools | Visual Studio C++ x86/x64 component detected; compiler not on normal PATH | Activated compiler or clean native build |
| CMake | VS CMake component detected; standalone executable not on normal PATH | CMake invocation or project build |
| Java / Android | OpenJDK 25.0.4 and Android SDK ADB 1.0.41 detected outside PATH | Gradle/AGP compatibility or connected-device access |
| Kotlin / CUDA toolkit | Kotlin compiler and NVCC not detected | Android build or CUDA build compatibility |
| GPU | `nvidia-smi` observes RTX 3050 and driver 581.95 | CUDA runtime compatibility, thermal headroom or inference speed |

Raw redacted JSON/CSV and specialist handoffs remain under ignored `.local/bench/M0-01/`; they are not committed. The summary above is the persistent report. No model was downloaded or launched. No CPU/GPU throughput, latency, temperature, wall power, sustained pressure, multilingual accuracy, vision or tool success has been measured. M0-04/M0-05 remain gated.

## M0-02 · Source manifest complete; benchmarks blocked

The [source manifest](docs/development/M0_MODEL_MANIFEST.md) and independent QA review are complete. The manifest pins llama.cpp v1.2.0 and lists publisher revisions/licenses plus third-party GGUF metadata for all nine candidates. This is source evidence only: no runtime or model file was downloaded, no candidate was selected, and no benchmark was run. Revalidate revisions, licenses and file hashes immediately before any authorized acquisition.

M0-04 is blocked because the routine-development snapshot had 4.6 GiB available RAM, below the proposed 7 GiB pre-launch gate. M0-03 is blocked pending authorized physical OnePlus access. M0-05 waits on M0-04. M0-06 remains open; M0 is not signed off.

For M0, preserve the [CSV schema](reference/kit/results-template.csv). Keep raw runs in ignored `.local/bench/` using unique filenames. After each reviewed run, record the runtime and model hashes, tokenizer/template, sampler, quantization, actual offload, prompt length, context and client count. Separate cold launch, first request and warm p50/p95/p99. Include sample counts, failures, valid/correct counts, per-language accuracy, memory peaks, thermals, power and unavailable metrics. Follow reference §16 before generalizing.
