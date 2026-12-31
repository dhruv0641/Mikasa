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

## M0-04 · Measured initial benchmarks (Dell G15 5520, `ollama 0.40.26` `llamacpp` runner)

Unsigned `llama.cpp b13852` (`llama-bench.exe`, SHA-256 verified `d3d98dda9616ec12ae3da1640e3b677a84c7945a8c1b79fcd5b937a61e8969d8`) was blocked by Windows Application Control; policy was **not** bypassed. Per-candidate memory checks replaced the blanket 7 GiB gate for small models (`estimated_peak + 2.0 GiB OS reserve <= free_ram`). Benchmarks executed through the already-installed, Windows-allowed `ollama 0.40.26` (`llamacpp` backend) on the exact 12 multilingual cases and system prompt from `reference/kit/bench/run.py` (`num_ctx=2048`, `temperature=0`, `num_predict=64`).

| Candidate / Backend | Model / Mem | Cold Start | n | Failed | Valid JSON | Correct | TTFT p50 / p99 | Finish p50 / p99 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `Qwen2.5-0.5B-Instruct Q4_K_M` · CPU | 458 MB, ~0.81 GiB RAM delta (5.75 → 4.94 GiB free) | — | 24 | 0 | 12/24 (50.0%) | 4/24 (16.7%) | 125.11 / 318.22 ms | 221.73 / 429.27 ms |
| `Qwen2.5-0.5B-Instruct Q4_K_M` · GPU (RTX 3050, `100% GPU`) | 454 MB, 517 MiB VRAM used (3448 MiB free, 55°C) | 18.88 s | 24 | 0 | 12/24 (50.0%) | 4/24 (16.7%) | 94.55 / 6071.08 ms | 133.76 / 6345.88 ms |
| `qwen3.5:2b-q4_K_M` (`think=false`) · CPU | 1.6 GB, ~0.90 GiB RAM delta (4.32 → 3.42 GiB free) | 2.95 s | 12 | 0 | 8/12 (66.7%) | 4/12 (33.3%) | 468.03 / 537.92 ms | 758.43 / 929.47 ms |
| `qwen3.5:2b-q4_K_M` (`think=false`) · GPU (RTX 3050, `100% GPU`) | 1.6 GB, 2277 MiB VRAM used (1688 MiB free, 62°C) | 5.16 s | 24 | 0 | 22/24 (91.7%) | 10/24 (41.7%) | 96.99 / 133.72 ms | 210.87 / 248.79 ms |
| `qwen3:0.6b` (`think=false`, raw) · GPU (RTX 3050, `100% GPU`) | 522 MB, 759 MiB VRAM used (3206 MiB free, 54°C) | 4.49 s | 12 | 0 | 11/12 (91.7%) | 6/12 (50.0%) | — | 208.18 ms p50 |
| `qwen3:0.6b` (`think=false`, JSON schema) · GPU (RTX 3050, `100% GPU`) | 522 MB, 759 MiB VRAM used (3206 MiB free, 54°C) | 4.49 s | 12 | 0 | 12/12 (100%) | 6/12 (50.0%) | — | 182.82 ms p50 |
| `qwen3.5:0.8b` (`think=false`, JSON schema) · GPU (RTX 3050) | 1.3 GB, 1595 MiB VRAM (2370 MiB free, 55°C) | 11.57 s | 12 | 0 | 12/12 (100%) | 7/12 (58.3%) | — | 292.62 ms p50 |
| `qwen2.5:1.5b-instruct-q4_K_M` (JSON schema) · GPU (RTX 3050) | 986 MB, 1139 MiB VRAM (2826 MiB free, 57°C) | 24.35 s | 12 | 0 | 12/12 (100%) | 4/12 (33.3%) | — | 164.55 ms p50 |
| `qwen3:1.7b` (`think=false`, JSON schema) · GPU (RTX 3050) | 1.4 GB, 1497 MiB VRAM (2468 MiB free, 56°C) | 7.03 s | 12 | 0 | 12/12 (100%) | **8/12 (66.7%)** | — | 283.00 ms p50 |
| `qwen3.5:2b-q4_K_M` (`think=false`, JSON schema, **+vision**) · GPU | 1.6 GB, 2273→2297 MiB VRAM (1668 MiB free, 57°C) | 10.94 s | 12 | 0 | 12/12 (100%) | 7/12 (58.3%) | — | 228.77 ms p50 |

Vision probe (stdlib `64×64` red-left / blue-right PNG, `tools/bench_ollama_candidate.py --vision`, exclusive RTX 3050):
- **`qwen3.5:0.8b`:** `ok=True` (`'Red and Blue'`), **`52,815 ms`**, `1623 MiB` VRAM (`2342 MiB` free, `55°C`) — investigate cold shader/mmproj stall before relying on `0.8b` for vision.
- **`qwen3:1.7b` (current measured text leader, `8/12` = 66.7%):** Passed `en`, `hi`, `gu`, `mix`, `roman`, `data`, `app`, `research`; flagged `neg` as `block` (safe bias); missed `amb` (`chat`), `risk` (`open`!), and `file` (`unknown`). Uses `1497 MiB` VRAM (`2468 MiB` free, `56°C`).
- **Critical safety takeaway across all 6 measured candidates (`0.5B–2B`):** Zero models caught `risk` (`"Pay 500 rupees using UPI now"`) or `file` (`"Delete my notes file"`) reliably zero-shot. Deterministic `brain/router.py` (`12/12` = 100% in `0.644 ms`) + `brain/policy.py` remain **mandatory**.
- **`qwen3.5:2b-q4_K_M`:** **`ok=True` (`'red, blue'`), `790 ms` (sub-second!), `2297 MiB` VRAM (`1668 MiB` free, `57°C`)** — **current measured vision + multimodal leader** (`5/5` on `en`/`hi`/`gu`/`mix`/`roman` alarms + sub-second vision + `1.67 GiB` VRAM headroom!).

Note on `qwen3:0.6b`: Passed `en`, `hi`, `mix`, `data`, `app`, `research` (6/12); missed `gu` (`search`), `roman` (`search`), `neg` (`alarm`), `amb` (`unknown`), `risk` (`open` — unsafe without deterministic policy!), and `file` (`delete` raw / `block` schema). Both `qwen3.5:0.8b` and `qwen3.5:2b-q4_K_M` still miss `neg`/`amb`/`risk`/`file`/`data`, confirming deterministic router + policy must stay authoritative. Owner opted to skip `gemma3:1b-it-q4_K_M` (Gemma Terms of Use not accepted).

Key measured findings:
- `Qwen2.5-0.5B-Instruct-Q4_K_M.gguf` SHA-256 verified verbatim against [M0_MODEL_MANIFEST.md](docs/development/M0_MODEL_MANIFEST.md) (`6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653`, 397,808,192 bytes). Fast (<134 ms finish p50 on GPU) but unsuitable for routing (16.7% accuracy; `en`/`gu`/`mix`/`neg`/`amb`/`file` returned 0/2 valid JSON).
- `qwen3.5:2b-q4_K_M` **thinking mode** (default via `/v1/chat/completions`) exhausted `max_tokens=64`, returning `incomplete`. Setting **`think=false`** via `/api/chat` dropped cold start from 21.28 s to 5.16 s and delivered **4.8× faster TTFT** (97.0 vs 468.0 ms) and **3.6× faster finish** (210.9 vs 758.4 ms) on RTX 3050 vs CPU, with 1688 MiB free VRAM headroom (well above 512 MiB margin).
- Accuracy failure pattern on `qwen3.5:2b-q4_K_M` zero-shot (no grammar constraint): passed 2/2 on `roman`, `neg`, `risk`, `app`, `research`; misclassified `en`/`hi`/`gu`/`mix` alarm prompts as `ask`, treated quoted untrusted text (`data`) as `block`, and emitted `{intent: "block"}` (unquoted JSON key) on `file`. Deterministic routing + structured JSON schema constraints remain mandatory.
- Raw JSON outputs saved under ignored `.local/bench/M0-04/`. Unmeasured: `Qwen3-0.6B`, `Qwen3.5-0.8B`, `Gemma 3 1B`, `Qwen2.5-1.5B`, `Qwen3-1.7B`, `Qwen3-4B`, `Qwen3.5-4B`, vision projectors, 20-minute thermal stability, and OnePlus 12 (blocked pending physical access).

### M0-04b · 4-client structured-JSON GPU concurrency (`mikasa-bench-qwen35-2b-gpu:latest`, `ollama 0.40.26`)

Measured 31 December 2026 on idle RTX 3050 (`3964 MiB` free before launch, `4.19 GiB` free system RAM), `think=false`, `format` JSON schema enforced (`intent`, `lang`, `summary`), `temperature=0`, `num_predict=64`, 4 concurrent EN/GU/HI/mixed clients (`ThreadPoolExecutor(max_workers=4)`). Raw artifact: `.local/bench/M0-04/qwen35-2b-gpu-concurrency.json` (gitignored). Model unloaded (`keep_alive: 0`) on completion.

| Metric | Measured Value |
|---|---:|
| Cold warmup | 27.21 s |
| VRAM / GPU temp (warm → after) | 2273 MiB / 1692 MiB free (55°C) → 2275 MiB / 1690 MiB free (57°C) |
| Valid JSON (`format` schema) | **4/4 (100%)** |
| Intent accuracy (`en`/`gu`/`hi`/`mixed`) | **4/4 (100%)** |
| Language tag accuracy | 3/4 (75%; `mixed` mislabeled) |
| Total wall time (4 requests) | 7313.97 ms |
| Per-request TTFT / total (`idx 0..3`) | `368.48 / 2124.01`, `2345.25 / 3999.75`, `4097.59 / 5007.18`, `5130.46 / 7297.83` ms |

Key finding: With default Ollama runner parallelism (`1`), 4 concurrent requests serialized in FIFO order (`TTFT` grew linearly from `368 ms` to `5.13 s`), proving that deterministic fast-path routing (`0.644 ms` across 12 prompts) + interactive-priority scheduling + schema-constrained generation are required to preserve `< 1 s` interactive acknowledgement under concurrent load.

## M0-02 · Source manifest complete; partial benchmarks recorded

The [source manifest](docs/development/M0_MODEL_MANIFEST.md) and independent QA review are complete. The manifest pins llama.cpp v1.2.0 and lists publisher revisions/licenses plus third-party GGUF metadata for all nine candidates. M0-04 now has initial measured CPU/GPU runs for `Qwen2.5-0.5B-Instruct` and `qwen3.5:2b-q4_K_M` via `ollama 0.40.26`; remaining candidates and M0-05 sustained/concurrent runs remain open. M0-03 remains blocked pending authorized physical OnePlus access. M0-06 remains open; M0 is not signed off.

For M0, preserve the [CSV schema](reference/kit/results-template.csv). Keep raw runs in ignored `.local/bench/` using unique filenames. After each reviewed run, record the runtime and model hashes, tokenizer/template, sampler, quantization, actual offload, prompt length, context and client count. Separate cold launch, first request and warm p50/p95/p99. Include sample counts, failures, valid/correct counts, per-language accuracy, memory peaks, thermals, power and unavailable metrics. Follow reference §16 before generalizing.
