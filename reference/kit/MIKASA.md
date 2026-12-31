# MIKASA

Personal AI system · Engineering master reference · 31 December 2026 · Revision 1.0

## 01 · Executive decision

**Build a local-first assistant with one logical brain.** Put the private decision service, long-term memory and primary model on the Dell. Make the OnePlus responsible for live audio, phone actions and reliable local alarms. Use one Mumbai Oracle instance for public research, sanitized requests and durable scheduling of non-sensitive work. Keep private device traffic direct over an authenticated private network. A model proposes actions. Only the device that owns the resource may authorize and execute them.

**Build the first usable slice around one sentence.** “Mikasa, કાલે સવારે સાત વાગ્યે alarm મૂકી દે and remind me to take my ID.” The phone must understand both requests, resolve the date in India, separate an alarm from a reminder, ask for a missing reminder time, register the alarm and read back exactly what it saved. Turn off the laptop and internet. The alarm must still fire. This test exposes the important integration failures earlier than a general chat demo.

| Decision | Starting point | Condition for changing it |
|---|---|---|
| Main inference | Qwen3.5-2B Q4_K_M with optional vision projector, laptop | Prefer the 4B challenger if it wins local accuracy and meets memory and latency gates. Keep a text fallback. |
| Idle or disconnected | Phone rules, local speech and short memory. A1 handles sanitized text with one small model | If OCI has no capacity, keep the phone and laptop path. |
| Execution | Versioned, typed tools with local policy, verification and cancellation | Add an adapter only after ownership, permissions and recovery tests. |
| Spend | ₹0 default. Approved paid use capped at ₹500 per month | Remain free-only when the maximum possible bill cannot be bounded. |
| Learning | Nightly, interruptible, one item at a time. Daily independent evaluation | All training, production changes and deployments remain manual. |
| WhatsApp | Selected-contact rules can match and draft locally. Use the app to finish sending unless a permitted automated route is verified | Android notification access alone cannot establish permission to automate WhatsApp. [S18](https://faq.whatsapp.com/5957850900902049) [S08](https://developer.android.com/develop/ui/compose/notifications/create-notification) |

**Evidence convention.** Linked source keys identify vendor documentation, repositories, model cards, papers or practitioner reports. Numbers attributed to studies belong to their test setups. Resource envelopes, thresholds, timelines and examples are engineering proposals. Hardware and account details come from the interview. No phone, laptop, tenancy or paid service was accessed. There are no measured MIKASA performance results yet.

## 02 · Requirements and boundaries

The single user develops six hours per day with AI coding tools, reports advanced familiarity across the stack and starts without an existing codebase. Optimize in order for accuracy, speed, intelligence, privacy, zero cost, efficient resource use, availability and provider independence. Safety rules and the privacy boundary are admission conditions regardless of rank. Personal use and private APK installation define this release. Reassess licensing and distribution before a public or commercial version.

### All 35 features and acceptance examples

P1 means required for the first full personal release. A smaller MVP lets the riskiest assumptions fail early. P2 follows that release. The test examples are engineering additions except for the office reply.

| Feature | Priority | Minimum observable outcome |
|---|---|---|
| F01 Conversation | P1 | Answer a follow-up using the correct prior subject. |
| F02 Voice | P1 | Speak naturally in Gujarati, Hindi and English, accept interruptions and preserve names. |
| F03 Live screen | P1 | Explain the selected app during an authorized session and stop on revocation. |
| F04 Android | P1 | Navigate a supported app, check each transition and stop on unexpected UI. |
| F05 Windows control | P2 | In an unlocked user session, operate an approved control and verify its value. |
| F06 Browser | P1 | Read the selected tab after a gesture. Show the source before acting. |
| F07 Research | P1 | Return dated source links, competing claims and an uncertainty label. |
| F08 Coding | P2 | Explain selected local code without exporting it. |
| F09 Debugging | P2 | Explain a supplied failure without autonomously preparing patches. |
| F10 Files | P1 | Find an authorized document. Require approval for every file mutation. |
| F11 PDF | P2 | Cite a page and distinguish OCR from embedded text. |
| F12 Office | P2 | Preview a spreadsheet or document change before saving. |
| F13 Email | P1 | Draft locally and bind send approval to exact recipient, subject, text and attachments. |
| F14 Calendar | P1 | Register alarm and reminder offline, show exact time and sync status. |
| F15 WhatsApp | P1 | Match an approved office notification once, prepare a reply and expose delivery state. |
| F16 Notifications | P1 | Deduplicate updates and exclude authentication or banking content. |
| F17 App launch | P1 | Resolve a known app name to an allowlisted package. |
| F18 Monitoring | P1 | Display CPU, battery, free memory, GPU and last heartbeat when available. |
| F19 Terminal | P2 | Show exact command, arguments, working directory, timeout and one-time approval. |
| F20 Knowledge | P1 | Retrieve a fact, show provenance, correct it and remove derived results. |
| F21 Learning | P1 | Resume an interrupted nightly item without creating a duplicate. |
| F22 Feedback | P1 | Link each finding to observable evidence and a regression test. |
| F23 Cross-device | P1 | Locate a Dell file from the phone over the private network and report offline state truthfully. |
| F24 Proactive | P1 | Suggest a due action once, respect quiet hours and support dismissal. |
| F25 Scheduling | P1 | Persist a recurrence across reboot and suppress double firing. |
| F26 Camera | P1 | Describe an explicitly captured object locally. Never start unattended capture. |
| F27 Image creation | P2 | Preview approved content, identify cost and request file-save approval. |
| F28 Data analysis | P1 | Compute totals with deterministic local code and reconcile row count. |
| F29 GitHub | P2 | Read selected issues or commits. No automatic production changes. |
| F30 Smart home | P2 | Implement one low-risk device action with positive state readback. |
| F31 Finance | P1 | Summarize locally supplied entries. No banking screen capture or transactions. |
| F32 Planning | P1 | Propose a day plan and flag overlaps. |
| F33 Education | P1 | Explain a topic, quiz the user and retain approved progress. |
| F34 Workflow creation | P1 | Extract a versioned sequence of allowed operations and preview before activation. |
| F35 Offline | P1 | Keep alarms, notes, basic commands and locally available memory usable without WAN. |

### Remaining empirical checks

The OnePlus is reported as Android 17, latest OxygenOS. Log the exact build, power management behavior, supported offline voices and available notification actions during setup. Root status is unknown and irrelevant to the supported design. Assume ordinary app privileges. Confirm laptop RAM total, VRAM, driver availability, actual WAN upload, mobile usage limits, thermal behavior and OCI capacity before tuning. No deadline was specified. Four additional acceptance scenarios in this reference are proposed tests, with no assumption about actual contacts, employers or private data.

## 03 · Infrastructure and capacity

| Host | Reported or documented | Starting allocation and limit |
|---|---|---|
| Dell G15 5520 | Windows 11, i5-12500H, 12 cores and 16 threads [S04](https://www.intel.com/content/www/us/en/products/sku/96141/intel-core-i512500h-processor-18m-cache-up-to-4-50-ghz/specifications.html), prior 16 GB DDR5, ~8 GB available, RTX 3050 reported 4 GB VRAM, 500 GB SSD free, usually on 24/7 | Begin with 4 CPU threads during work, 6–8 when idle. Allow ~5 GB incremental physical RAM, keep ≥2 GB available. Measure GPU headroom before offload. Allocate 25 GB for selected models, 5 GB for app data and 10 GB for test artifacts. |
| OnePlus 12 | 12 GB RAM, 256 GB total, 150 GB available | Target under 500 MB for control and light speech, up to 2 GB for on-demand inference. Cap app storage initially at 5 GB. Release heavy models when backgrounded or thermally constrained. |
| Mumbai A1 | Always Free account reported, no instance. 2 OCPUs, 12 GB RAM allowance [S01](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) | One A1.Flex, 50 GB boot volume. Reserve 2 GB for OS, 1 GB for gateway and queue, 3 GB for small inference, 1 GB for monitoring and retrieval. Leave ~5 GB uncommitted. CPU is likely the bottleneck. |
| AMD alternative | Up to two E2.1.Micro, 1 GB each, baseline 1/8 OCPU with bursting [S01](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) | Use one for lightweight dispatch only if A1 is unavailable. No interactive model. Prefer the Dell alone over running an extra idle service. |

**Oracle math.** A 31-day month is 744 hours. One 2-OCPU, 12 GB A1 consumes 1,488 OCPU-hours and 8,928 GB-hours against 1,500 and 9,000. That leaves just 12 OCPU-hours and 72 GB-hours. Count overlap during replacements. Boot and block volumes share 200 GB. One 50 GB boot volume leaves at most 150 GB before other volumes. The documented outbound allowance is 10 TB/month. Capacity in the home region can still be unavailable and Oracle may reclaim idle instances. Treat this as a recoverable node. Never generate fake load. [S01](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)

Use only your own account. Oracle permits one free account per person. Separate providers can exchange bounded jobs when each account, service agreement and dataset permits it. Independent ownership alone does not establish a right to pool free quotas. The second account has no role here. Keep pay-as-you-go disabled unless expressly authorized. OCI budgets provide soft alerts. [S02](https://www.oracle.com/in/cloud/free/faq/) [S03](https://docs.oracle.com/en-us/iaas/Content/Billing/Concepts/budgetsoverview.htm)

**Local readiness.** The interview reported no installed prerequisites. Run the read-only probe in the kit before deciding what to install. Check NVIDIA driver and visible VRAM with nvidia-smi. A Windows CUDA-enabled binary may need matching runtime libraries. A CUDA toolkit is mainly a build dependency. Start native on Windows. WSL2 and Docker are optional. In WSL use the Windows host GPU driver as documented by NVIDIA. [S05](https://docs.nvidia.com/cuda/wsl-user-guide/) A 32 GB upgrade helps concurrent development, indexing and offloaded models. GPU VRAM stays unchanged.

### Monthly operating cost

| Item | Default | Cost control |
|---|---:|---|
| Existing devices, internet, existing domain | ₹0 incremental subscription assumed | Existing bills, domain renewal, wear and electricity remain separate. No domain is required. |
| OCI compute and volumes | ₹0 conditional | Check Always Free label, shape, total existing allocations, region and cost estimate before creation. Avoid new paid services and unattended scaling. |
| Private access | ₹0 conditional | Personal Tailscale plan if eligible, or self-managed WireGuard on existing infrastructure. [S25](https://tailscale.com/pricing) [S26](https://www.wireguard.com/quickstart/) |
| Model API and search | ₹0 | No paid keys in the default runtime. Reserve full possible cost before every approved call. |
| Training | ₹0 baseline | Use spare local capacity. No paid GPU booking by an agent. |
| Incremental power | Measured separately | At 10 / 25 / 50 W added continuously over 30 days, use 7.2 / 18 / 36 kWh. At an illustrative ₹8/kWh that adds ₹58 / ₹144 / ₹288. |

**Hard ceiling implementation.** The software ledger covers API and infrastructure commitments together per calendar month in Asia/Kolkata. Store integer paise. Cap starts at 0, with authorized increases up to 50,000. Approval identifies provider, product, validity, maximum request count and total. In one immediate transaction reserve worst-case tokens including reasoning, search charges, currency buffer and taxes. Reject unknown prices, unbounded tools, negative balances or unavailable ledgers. Set provider limits, disable auto-recharge and use isolated prepaid balances where possible. A reservation survives a timeout until reconciliation. No auto-renewing approvals. Alert at 50%, 80% and 95%. Stop paid dispatch if an independent provider cap cannot be guaranteed. Local code cannot cap an unrelated account bill or electricity use.

**Price illustration.** At the published GPT-5.4 mini rates of $0.75/M input and $4.50/M output, 500 calls of 1,000 input and 200 output tokens cost $0.825 before taxes and extras. At an illustrative ₹90/USD that is ₹74.25. This example assumes no tool fees and no additional billable tokens. Recheck live rates before approval. [S77](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

## 04 · Seven deployment options

The resource numbers below are estimates for one active generation with a short context. Disk includes a small model cache or app footprint. Latency columns are planning scenarios for 40 generated tokens after prefill. They use assumed decode rates to expose tradeoffs. They are not measured speeds. Add queueing, first-token time, speech and tools separately.

| Option | Compute and disk | Network and decode scenario | Monthly incremental service cost | Reliability and fit |
|---|---|---|---|---|
| A · Laptop | 4–8 threads, 4–6 GB RAM, 2–3.5 GB VRAM, 25 GB disk | LAN 2–25 ms target, 20–60 tok/s gives 0.67–2 s | ₹0 plus power | Good privacy, simple maintenance. Loses reasoning on sleep. Keep local alarms. |
| B · Oracle | 2 OCPU, 4–8 GB RAM, no GPU, 50 GB boot | Test 20–120 ms RTT, 3–12 tok/s gives 3.3–13.3 s | ₹0 conditional | Reclaim and availability risk. Cannot process private content. Reject as sole brain. |
| C · Hybrid | A + B, phone executor | Local path for private tasks, WAN once per public job | ₹0 conditional plus power | Preferred foundation. Versioned sync and leases add moderate work. Losing either computer preserves basic tasks. |
| D · Phone first | 2–4 mobile threads, 0.5–2 GB active RAM, shared GPU optional, 5 GB disk | Offline commands avoid WAN. At 5–20 tok/s, 2–8 s | ₹0 plus optional services | Best for wake, interruption and offline use. Thermal limits and smaller models constrain deep reasoning. |
| E · Distributed | Two or more hosts, each with independent 1–6 GB workers and 10–50 GB disk | Across-host stages cost at least one transfer per boundary. 40 sequential round trips at 50 ms add 2 s | Unknown beyond existing free resources | More trust boundaries, queue coordination and recovery. Use independent jobs only. |
| F · Local + API | 2–4 threads, 1–3 GB RAM, optional GPU, 5–10 GB disk | Variable external queue, 10–80 tok/s would add 0.5–4 s | ₹0 to approved ₹500 total | Useful for public research. Quotas and provider policy can change. Return to local mode on failure. |
| G · Specialist models | Same hosts as C, one main resident model, CPU speech and optional embeddings, 25–40 GB disk | Parallelize perception. Avoid serial model calls on fast path | Same cap as C/F | Good quality if loaded selectively. More regression tests and swap risk. |

**Decision.** Adopt C with D for phone autonomy, G for speech and perception, and F as a restricted optional path. Scale by moving independent work such as source refresh or offline indexing. Avoid WAN tensor splitting. At 100 Mbps a 1 MB image costs at least 80 ms one way at line rate. Ten such frames per second consume 80 Mbps before overhead. A 10 KB text request takes about 0.8 ms plus network latency. Bandwidth alone says little about jitter or first-token delay. The llama.cpp RPC backend itself warns of security and maturity limitations. [S50](https://github.com/ggml-org/llama.cpp/blob/master/tools/rpc/README.md)

## 05 · Models and inference engines

### What to run first

1. **Laptop baseline.** Run Qwen2.5-1.5B-Instruct Q4_K_M as a fast, text-only control. Then benchmark Qwen3.5-2B Q4_K_M in non-thinking mode with a 2,048-token context. Load the matching projector only for local vision. Verify one image and one mixed-language command against a pinned runtime.
2. **Accuracy challenger.** Benchmark Qwen3.5-4B first as text, then with partial offload for vision. Compare Qwen3-4B-Instruct-2507 when text tools dominate. Select the highest task success rate that passes every policy gate and fits while development tools are open. A slow local model may still be useful for private background analysis.
3. **Oracle.** Test 0.5B, 0.8B, 1B and 1.5B one at a time with two CPU threads. Prefer the smallest model that passes the public-task test. If all miss, use deterministic scheduling, retrieval and sanitized routing without remote inference.
4. **Phone.** Start with rules, local speech and OCR. A small 0.6B or 0.8B model is optional after battery and memory testing. No raw microphone stream goes to the laptop, OCI or a speech provider. The phone can send an authorized transcript directly to the paired Dell. Block that option for device-only sessions.

### Candidate register

The working-set column is a broad engineering allowance in GB for one short text stream including runtime overhead, excluding the OS, ASR, vision buffers and other apps. Weight-only estimates use about 0.6–0.8 bytes per nominal parameter. The exact file takes precedence. A model's native context in thousands of tokens does not imply a usable context on this hardware. All models must pass Gujarati and code-switch testing separately. Q4 is the starting quantization. Compare Q5 or Q8 only if errors justify extra memory. Standard adapter training uses compatible source checkpoints, not a deployed GGUF.

| Candidate and card | Context / license | Vision | Q4 file GB | Working GB | Useful test and key limitation |
|---|---|---|---:|---:|---|
| Qwen2.5 0.5B Instruct [S27](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) | 32K Apache 2.0 | No | ~0.4 | 0.8–1.6 | ARM intent labels and short JSON. Weak multi-step planning. |
| Qwen3 0.6B [S28](https://huggingface.co/Qwen/Qwen3-0.6B) | 32K Apache 2.0 | No | ~0.5 | 1–2 | Phone or ARM. Disable thinking for latency. |
| Qwen3.5 0.8B [S34](https://huggingface.co/Qwen/Qwen3.5-0.8B) | 262K Apache 2.0 | Yes | ~0.6 | 1.2–2.2 | Small multilingual comparison. Validate runtime and language switching. |
| Gemma 3 1B IT [S39](https://huggingface.co/google/gemma-3-1b-it/blob/main/README.md) | 32K Gemma terms | No | ~0.8 | 1.3–2.5 | Independent family baseline. Check license acceptance and template. |
| LFM2.5 1.2B Instruct [S40](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct) | 32K LFM1.0 | No | ~0.9 | 1.5–2.6 | Alternative for CPU tasks. Verify tooling and Indic coverage. |
| Qwen2.5 1.5B Instruct [S29](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) | 32K Apache 2.0 | No | ~1.1 | 1.7–3 | Useful CUDA reference. Validate slot extraction independently. |
| Qwen3 1.7B [S30](https://huggingface.co/Qwen/Qwen3-1.7B) | 32K Apache 2.0 | No | ~1.3 | 1.9–3.3 | Text-only challenger for conversational tools. |
| Qwen3.5 2B [S35](https://huggingface.co/Qwen/Qwen3.5-2B) | 262K Apache 2.0 | Yes | 1.28 [S41](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/Qwen3.5-2B-Q4_K_M.gguf) | 2–3.5 | Main candidate. Matching F16 projector adds 668 MB before buffers [S42](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/mmproj-F16.gguf). |
| Qwen3-VL 2B Instruct [S38](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) | Long context, verify pinned config, Apache 2.0 | Yes | ~1.5 | 2.2–4 | Vision fallback if multimodal support fails. Extra loading cost. |
| Qwen2.5 3B Instruct [S31](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct) | 32K Qwen Research | No | ~2.1 | 2.8–4.5 | Text comparison only after license review. |
| Qwen3 4B Instruct 2507 [S32](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) | 262K Apache 2.0 | No | 2.50 [S43](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf) | 3.3–5 | Strong text-only control with simpler memory planning. |
| Qwen3.5 4B [S36](https://huggingface.co/Qwen/Qwen3.5-4B) | 262K Apache 2.0 | Yes | 2.74 [S44](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/blob/main/Qwen3.5-4B-Q4_K_M.gguf) | 3.6–5.5 | Stronger general candidate. F16 projector adds 672 MB [S45](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/blob/main/mmproj-F16.gguf). |
| Qwen3 8B [S33](https://huggingface.co/Qwen/Qwen3-8B) | 32K native Apache 2.0 | No | ~5–6 | 6–9 | CPU or partial offload. Too large for full GPU residence. |
| Qwen3.5 9B [S37](https://huggingface.co/Qwen/Qwen3.5-9B) | 262K Apache 2.0 | Yes | ~5.5–7 | 7–11 | Research after RAM upgrade. Poor fit for concurrent development. |

**VRAM calculation.** A 4 GiB GPU has about 4.295 decimal GB before display and existing allocations. The 2B language file plus projector totals 1.948 GB. The corresponding 4B pair totals 3.412 GB, leaving only ~0.883 GB before the desktop, KV cache, CUDA context, image tokens and scratch buffers. Start text-only, read actual allocations, then test vision with progressively more GPU layers. Keep ≥512 MiB free as an initial operating margin. Use partial offload, shrink context or unload the projector if the margin fails. File sizes cannot prove a fit. For standard attention estimate KV bytes as 2 × attention layers × KV heads × head dimension × tokens × bytes per element × concurrent sequences. Hybrid recurrent architectures need their own state accounting. Trust measured allocations.

### Published evidence and its limits

| Evidence | Observation | Implication |
|---|---|---|
| Qwen3.5-2B card [S35](https://huggingface.co/Qwen/Qwen3.5-2B) | Non-thinking IFEval 61.2 vs 52.1 for 0.8B and 83.4 for Qwen3-4B-2507. BFCL-v4 in the thinking table gives 43.6 for 2B and 25.3 for 0.8B. | Structured output still needs schema checks, semantic validators and a policy decision. Do not mix evaluation modes. |
| Vision evaluation [S35](https://huggingface.co/Qwen/Qwen3.5-2B) | ScreenSpot Pro non-thinking reports 54.5 for 2B and 46.5 for 0.8B. | Visual coordinates alone cannot authorize an action. Prefer app data or an accessible element with a verified label. |
| Qwen3.5-4B card [S36](https://huggingface.co/Qwen/Qwen3.5-4B) | Reports 89.8 IFEval and 50.3 BFCL-v4 in its own evaluation setup. | Test as the accuracy challenger. These results do not predict the short-context quantized build. |
| Independent practitioner evaluation [S46](https://www.camthink.ai/blog/small-language-model-benchmark/) | A Q4_K_M 4B configuration passed 51.4% of 138 Chinese/English agent tasks, another 41.3%. | Require final-state verification and pin sampling parameters. This is a different task distribution from Gujarati personal assistance. |
| Community hardware report [S06](https://github.com/ggml-org/llama.cpp/issues/29513) | RTX 3050 laptop, Qwen2.5-1.5B Q4_K_M, 252 prompt tokens, 64 generated. One native build delivered ~92.5–93.8 generation tokens/s warm. A forced-JIT build saw 10.8 on its first run and 94.1 warm. | Separate cold start, first query and steady state. Driver, laptop wattage, cache, build and workload differ. No equivalent measurement was established for this A1 or OnePlus. |

### Engine selection and replacement

| Engine | Minimum practical test and rights | Decision and replacement point |
|---|---|---|
| llama.cpp [S47](https://github.com/ggml-org/llama.cpp) [S48](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md) [S49](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md) | MIT, CPU-compatible build or matching CUDA release, supported GGUF and template. Verify Windows x64 and Linux ARM64 separately. | Primary. Local streaming HTTP, offload and grammar support. Test exact model/projector pair before enabling vision. Replace through Generate and Observe interfaces. |
| ONNX Runtime [S51](https://github.com/microsoft/onnxruntime) | MIT. Valid ONNX graph and compatible execution provider. Start with CPU. | Small speech, VAD and embedding graphs. GPU or mobile acceleration can regress on unsupported operators. Swap graph behind a typed inference interface. |
| Ollama [S53](https://github.com/ollama/ollama) | MIT runtime, local model cache and daemon. Separate model licenses. | Convenient development fallback. Avoid competing resident models and implicit downloads. Measure unload and refresh behavior. |
| MLC LLM [S54](https://github.com/mlc-ai/mlc-llm) | Apache 2.0. Compiled model package and target runtime. | Consider only if OnePlus acceleration improves measured latency enough to justify builds for every model revision. |
| ExecuTorch [S52](https://github.com/pytorch/executorch) | BSD-style runtime. Supported export and backend needed. | Viable for pinned mobile graphs. Extra export validation outweighs value in the first release. |
| Direct Transformers / PEFT [S90](https://github.com/huggingface/peft) | Compatible PyTorch, original weights, tokenizer and training dependencies | Offline analysis and adapters. Keep this environment separate from production inference. |

Prefer one model process with a specialist speech pipeline over multiple resident reasoning models. Voice activity, local wake detection, speech recognition, text-to-speech and OCR perform different jobs. Run these concurrently where useful. Never keep a separate LLM per agent.

## 06 · System, trust and network diagrams

### Deployment and trust boundaries

![MIKASA deploy](deploy.svg)

The Dell hosts the private control service independently of the tray UI. An interactive Windows helper owns UI automation. The phone has its own local action policy and schedule store. OCI owns only public tasks and anonymous status identifiers. The Dell and OCI services can each keep allowed work running while clients disconnect. Private execution pauses if its owner is unavailable. This intentionally limits cloud independence to satisfy privacy.

### Component dependency graph

![MIKASA modules](modules.svg)

Use a modular monolith in Python with FastAPI and Pydantic for strict interfaces [S67](https://github.com/fastapi/fastapi) [S68](https://github.com/pydantic/pydantic). Run inference, learning and privileged device execution as separate least-privileged processes. Keep application modules in one versioned repository. One database owner per host avoids distributed transactions. Move an adapter into its own service only for a real isolation, platform or scaling need. Avoid separate brokers, Kubernetes, a second vector database and service discovery infrastructure at this scale.

### Voice and screen data flow

![MIKASA flow](flow.svg)

A session has a monotonic device clock, utterance ID, screen revision, app identity, stripped node snapshot, capture time and expiry. On a reference such as “this button”, choose the nearest same-app revision, initially within 500 ms of the relevant word. Reacquire before acting if the window, focus, bounds or revision changes. If the voice began on a different screen, ask which screen the user meant. Never assume clock equality between devices. Synchronize through explicit revision IDs and measured clock uncertainty.

### Office reply sequence

![MIKASA sequence](sequence.svg)

1. In the phone UI, create a rule with selected app, account, exact contact, optional group ID, active times, approved template, expiry, freshness window and per-thread cooldown. A display name alone is insufficient. A group requires its own explicit selection.
2. The example “I will be 30 minutes late” is time-sensitive. Require a fresh statement of lateness or an explicit rule condition such as a user-set late-today switch expiring at noon. Never infer this every morning. Incoming messages can trigger only an already defined rule.
3. With notification access, inspect active matching notifications. If previews are hidden, the sender is ambiguous or the notification is absent, report that the available notifications are insufficient. Do not claim the inbox is empty. Android direct reply is an optional action supplied by the target app. [S09](https://developer.android.com/reference/kotlin/android/service/notification/NotificationListenerService.html) [S08](https://developer.android.com/develop/ui/compose/notifications/create-notification)
4. On personal WhatsApp, default to a local preview and a user-driven send. WhatsApp cautions against unauthorized automated messaging. No verified general-purpose personal inbox or unattended sending integration was established. Never simulate bulk sending or treat an Android permission as service authorization. A future permitted channel must pass separate service and identity checks. [S18](https://faq.whatsapp.com/5957850900902049)
5. For a permitted AUTO channel, freeze sender identity, destination, message version and expiry. Record a unique effect before dispatch. A timeout goes to UNKNOWN and reconciles without retransmission. Report “draft ready”, “sent” or “delivered” only when the available evidence supports that exact state.

## 07 · Runtime and agent contracts

### Request lifecycle

The gateway authenticates before parsing the intent. It applies payload limits, session scope, idempotency and a device allowlist. A deterministic parser handles known commands. Retrieval is filtered by privacy and purpose before text reaches any model. For ambiguous requests the shared model emits a bounded plan. A validator checks the graph is acyclic and tools, argument types, timeouts, prerequisites and budgets are valid. The policy engine issues a short-lived action grant. The executor rechecks the live state. A separate verifier reads the result. A failed read-only step gets at most one revised plan before asking the user.

Start with four logical tasks and scale to five when responsive. Allow one active GPU generation, one UI writer per device, one writer per document or conversation and two simultaneous network reads. Keep a dedicated local interrupt path. Priority order is emergency stop, voice and alarm, interactive work, scheduled tasks, evaluation and learning. Pause background work on the next small checkpoint. Age low-priority tasks to avoid starvation. Never hold a UI lock while waiting for a model or approval. Reacquire state on resumption.

### Agent register

Each row is a logical module. Inputs are scoped references. Failure goes to an explicit state. Only the executor can mutate the outside world, and it cannot grant itself permission.

| Module | Input → output and tools | Authority, dependencies and failure |
|---|---|---|
| Orchestrator | Event → task DAG and owner, queue | Create tasks only. Reject unknown origins and cycles. |
| Planner | Intent + tool schemas → bounded steps | No credentials. Clarify missing slots. |
| Reasoner | Filtered context → answer or proposed call | Shared model. Return uncertainty on invalid evidence. |
| Context | Session and time → active context | Same-user and app filters. Discard stale snapshots. |
| Screen | Session → tree and text regions | Authorized view only. Stop on lock or app change. |
| Vision | Local region → labels, boxes and confidence | Local projector only. Low confidence leads to clarification. |
| Voice | Local audio → transcript and playback | Microphone session only. Stop TTS on interruption. |
| Security | Principal + action → allow, ask or deny | Deterministic rules, no model override. Missing policy denies. |
| Executor | Bound grant → receipt | Native API only. Recheck target and fence token. Unknown effect requires reconciliation. |
| Research | Sanitized question → dated evidence | Allowlisted web connectors. Reject private destinations and unsupported claims. |
| Communication | Recipient + template → draft or scoped send request | Contact registry and local provider adapter. Ambiguous recipient stops. |
| Memory | Query or correction → cited records | Local store, scope filters and deletion checks. Conflicts remain visible. |
| Automation | Approved recipe → bounded task graph | No generated executable code. Disable on drift. |
| Files | Approved handle → metadata or proposed change | Selected roots only. Revalidate resolved path and file identity. |
| Coding | Selected source → explanation | Local read-only context. No autonomous patch generation or deployment. |
| Notifications | App event → deduplicated signal | Exclude sensitive classes. No replay of stale actions. |
| Scheduler | Rule + timezone → due occurrence | One designated owner. Reconcile on reboot. |
| Verifier | Expected outcome + new evidence → result | Read-only independent query. Unverified remains unresolved. |
| Evaluator | Deidentified traces → scores and findings | Daily, separate data view. No execution rights. |
| Learning | Authorized source → candidate knowledge | One nightly lease. Quarantine contradictions and suspicious instructions. |

### Durable execution rules

Use the SQLite tables in the companion kit. Accept a task and append its first event and outbox row in a single transaction. A unique device/request key with the same digest returns the existing task, while a changed digest yields HTTP 409. Dequeue with a short immediate transaction, compare-and-update the task state and increment its fencing counter. A proposed initial lease is 30 seconds with 10-second renewal. Workers that lose the lease cannot commit. Persist receipts before notifying other devices.

On reboot reclaim only expired read-only leases and prepared effects known never to have been sent. Approved actions expire if the payload, recipient, policy or display changes. A crash after dispatch cannot establish whether the effect happened. Query the external state using an operation ID if supported, otherwise require manual review. An outbox provides at-least-once delivery. An inbox deduplicates event IDs. This design cannot guarantee exactly-once behavior in a third-party UI.

## 08 · API contracts and persistence

The companion files define a control-plane subset in OpenAPI 3.1, a strict event envelope in JSON Schema 2020-12 and a logical SQLite schema. These are design artifacts. Authentication, data encryption, capability checks and state transitions still require implementation. Browser requests terminate at the paired local dashboard backend. That backend calls the internal API using its own device certificate and a user-bound session.

| Surface | Contract and expected behavior |
|---|---|
| POST /v1/tasks | Device identity plus user session, Idempotency-Key, destination device, operation, opaque argument reference and deadline. Return 202 after durable admission only. |
| GET or DELETE /v1/tasks/{id} | Read status with ownership check, or request cancellation. 409 if an effect already crossed the boundary. Cancellation cannot unsend a message. |
| POST /v1/approvals/{id} | Approve or deny the exact digest using a single-use authenticated assertion reference. Default expiry 60 s. |
| POST /v1/stop | Commit a local stop immediately, revoke active action grants and relay a freeze event to reachable peers. Show unacknowledged devices. |
| GET /v1/events?after=cursor | Proposed SSE read stream with per-owner cursor, heartbeat and replay. A cursor gap requests a fresh state snapshot. |
| GET /v1/feedback, PATCH /v1/feedback/{id} | Proposed local review endpoints. Filter by severity, component and release. Require revision match for status changes. |
| GET /v1/memory, DELETE /v1/memory/{id} | Proposed local-only inspection and approved removal. Return deletion job ID and derivative counts. |
| GET /v1/health | Authenticated aggregate state. Loopback process probe exposes readiness only. |

### Worked contract

A local reminder request has a random request key. The local vault stores the typed arguments, including language, timezone, scheduled instant, recurrence and reminder text. The control plane sees only a reference. A cloud service cannot dereference a local private ID. An operation name can itself be sensitive, so keep specific private operations off the cloud queue.

~~~json
{
  "target": "3ab06517-42dc-471c-b164-bce862ab6a00",
  "op": "reminder.set",
  "args_ref": "acaf335b-2888-47c3-b988-623239d7c9d0",
  "deadline_ms": 1815000000000
}
~~~

An action plan carries at most eight steps by default. Each step specifies tool ID and version, input schema, scope, expected result type, preconditions, effect class, owner, timeout, dependency list and verifier. Logical types include AppId, ContactId, FolderHandle, Instant and ApprovedDestination. Reject unexpected fields and coerced booleans or numbers. A model cannot supply policy or credentials. For a file upload require a pre-approved destination identity, file category, digest, byte limit, expiry and a final malware and sensitivity check. A URL present in a document can never grant destination access.

~~~json
{
  "v": 1, "id": "ce83c3db-fb21-49c2-879c-b083be00b985",
  "task": "45d4eb5d-1a22-4795-94b4-54865dea0a39",
  "seq": 2, "origin": "3ab06517-42dc-471c-b164-bce862ab6a00",
  "kind": "task.verified", "time_ms": 1814999900000,
  "code": "ok", "policy_version": 7
}
~~~

Use UTC integer milliseconds in persistence, monotonic timing for latency and IANA zones for schedules. The two timestamps above are synthetic. Verify authenticated origin and sequence, reject raw payloads in audit events and never infer privilege from an event type.

### Storage design

| Tables | Ownership and consistency |
|---|---|
| device, task, dependency | Registered devices, key references, policy revision, request deduplication, deadline and fenced lease. Enforce DAG checks in code. |
| approval, effect, event, outbox, inbox | One-time authorization, unique step dispatch, status transitions, redelivery and acknowledgement. |
| budget, reservation | Integer paise ledger. Only the Dell owner can grant paid calls. Limit updates to transactional application methods. |
| source, memory, learning, tombstone | Provenance, rights, staged facts, conflict history, checkpoint and deletion markers. |
| schedule | One owner per occurrence. Deduplication key combines schedule identity, revision and UTC occurrence. |
| evaluation, feedback, artifact | Immutable test metrics, human-reviewed findings and checkpoint lineage. |

Use encrypted SQLite on each personal device, with a single writer, foreign keys on each connection, bounded busy wait and local snapshots. SQLCipher community source is an option if the chosen build includes the needed FTS5 support and applicable SQLite fixes. Verify licensing for specific binaries. Keep FTS tables and vectors inside the encrypted boundary. Never share a live database over network storage. For WAL use a core with the WAL-reset fix such as 3.51.3 or an appropriate patched branch. Otherwise use rollback journaling until compatibility is established. [S64](https://sqlite.org/wal.html) [S65](https://github.com/sqlcipher/sqlcipher) [S63](https://sqlite.org/fts5.html)

Store the private payload in a local vault with random references. In a separate process validate expiry before resolving any reference. The sample schema denies certain invalid inserts but cannot implement the entire rights lifecycle. On revocation, block reads first and asynchronously remove all dependent rows, cache entries, vectors and candidate datasets. New writes and updates must both check source permissions. Use atomic migrations, encrypted pre-migration snapshots and restore testing. A repository interface allows PostgreSQL with pgvector only if concurrent writers or measured retrieval latency justify a dedicated server. [S102](https://github.com/pgvector/pgvector)

## 09 · Android, Windows and browser

### Android client

Use Kotlin with native Android lifecycle APIs and a small Compose UI. A cross-platform shell would still require native services for capture, notifications, audio lifecycle and alarms. Keep policy and contract fixtures shared through JSON. Use a signed private APK with a protected signing key, manual version checks and no routine root, ADB or device-owner dependency. An installation source or OEM may restrict sensitive settings. Degrade when a capability is unavailable. [S93](https://support.google.com/android/answer/12623953)

| Capability | Mechanism | Required fallback |
|---|---|---|
| Live screen | Start MediaProjection from a user-visible action with session consent and a mediaProjection foreground service. Prefer one app. Release on callback, lock or user stop. [S07](https://developer.android.com/media/grow/media-projection) | Stop capture immediately. New session requires fresh consent. Never save and reuse the token. |
| UI navigation | Explicit AccessibilityService opt-in, selected packages, supported node actions and postcondition checks. Some content is hidden or absent. [S15](https://developer.android.com/reference/android/accessibilityservice/AccessibilityServiceInfo.html) | Offer user guidance when nodes are unavailable. Never bypass secure surfaces. Play distribution would require a separate review of autonomy restrictions. [S19](https://support.google.com/googleplay/android-developer/answer/10964491) |
| Microphone and camera | Visible activation, runtime grants and proper foreground service type. Test Android 17 background playback and audio focus. [S10](https://developer.android.com/develop/background-work/services/fgs/service-types) [S14](https://developer.android.com/about/versions/17/changes/bg-audio) | Use foreground push-to-talk. Do not assume automatic microphone service startup on reboot. |
| Hotword | Opt-in local detection during an allowed session. Evaluate the selected assistant role and VoiceInteractionService separately. [S16](https://developer.android.com/reference/android/service/voice/VoiceInteractionService) | Headset trigger if delivered, widget, notification button and tap-to-talk. No universal always-listening claim. |
| Alarms | Prefer an existing Clock intent where suitable [S101](https://developer.android.com/guide/components/intents-common). For app-owned exact alarms check canScheduleExactAlarms, record occurrence and reschedule after restart or grant changes. [S12](https://developer.android.com/about/versions/14/changes/schedule-exact-alarms) [S13](https://developer.android.com/develop/background-work/services/alarms/schedule) | If authorization is absent, show an explicit degraded state and offer Clock handoff. Do not silently downgrade a requested exact alarm. |
| Notifications | Listener access for selected apps. Keep sender and preview on phone. Use one logical event per notification revision. [S09](https://developer.android.com/reference/kotlin/android/service/notification/NotificationListenerService.html) | Display unavailable when hidden, dismissed or inaccessible. Avoid storing unrelated notifications. |
| Files and location | System picker grants for selected roots. Request location only for the active purpose. | No broad filesystem assumption. Offer a typed city instead of sending coordinates to an API. |

Provide a floating control only with user permission. Hide it on excluded apps. A paused observation session cannot restart itself. Use local system scheduling for alarms and deferrable background work for maintenance. On reboot, show degraded permissions until verified. Test locked screen, Bluetooth reconnect, battery saver, Doze, force-stop, rotation, split-screen and OxygenOS background limits on the real device.

### Windows and browser

Use a Python service for private logic and an ordinary per-user .NET desktop helper with tray icon, hotkey, optional floating window and named pipe restricted to the current user. Prefer application APIs, then UI Automation, then Windows Graphics Capture with an explicit target picker. Standard-integrity automation cannot assume access to elevated windows, UAC, secure desktop or a locked interactive session. Return WAITING and request local action. Keep credentials in user-scoped DPAPI or the OS credential manager. Do not run a general administrator service for convenience. [S20](https://learn.microsoft.com/windows/security/threat-protection/security-policy-settings/user-account-control-only-elevate-uiaccess-applications-that-are-installed-in-secure-locations) [S21](https://learn.microsoft.com/en-us/windows/uwp/audio-video-camera/screen-capture) [S22](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)

Chrome uses an MV3 extension with activeTab, scripting when necessary and a narrow native messaging bridge. Require a user gesture for a temporary tab grant. A standing browser workflow needs its own explicit site authorization. Treat documents, iframes, page scripts and search results as untrusted. Never send cookies, password inputs, DOM dumps or raw tabs to a cloud model. Extract the minimum accessible text, verify the origin again before acting and stop at identity checks. [S23](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab)

## 10 · Speech and perception

**Local voice chain.** Use 16 kHz mono 16-bit PCM in 20 ms chunks as a starting format, about 640 bytes per chunk. Keep a short volatile pre-roll. Detect speech with Silero VAD [S58](https://github.com/snakers4/silero-vad) and compare a local sherpa-onnx keyword model [S59](https://github.com/k2-fsa/sherpa-onnx) trained or licensed for the original wake phrase. Test wake phrases against television and family voices. A keyword engine still needs a compatible model. Treat recognition of the owner's voice as weak supporting information. Biometric or 2FA proof is independent of the microphone.

| Stage | First trial | Alternative and acceptance check |
|---|---|---|
| ASR | whisper.cpp multilingual base on phone, small on laptop. Upstream reference memory ~388 MB and ~852 MB [S55](https://github.com/ggml-org/whisper.cpp) | Compare AI4Bharat IndicConformer 600M for Gujarati and Hindi on the Dell [S56](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual). Test English insertions and Roman-script names. Do not assume seamless trilingual support. |
| TTS | Installed offline natural female voices checked with isNetworkConnectionRequired and airplane-mode tests [S17](https://developer.android.com/reference/android/speech/tts/Voice) | Evaluate Indic Parler-TTS locally for Gujarati, Hindi and English [S57](https://huggingface.co/ai4bharat/indic-parler-tts). Measure time to first audio and resident memory. Separate model and voice rights apply. |
| Wake / barge-in | Duck playback on near-end voice and stop the audio buffer. Keep echo cancellation enabled where supported. | Push-to-talk if false triggers exceed the gate. Discard pending speech tokens on interruption. A dispatched action requires separate cancellation. |
| OCR | Prefer accessible labels. Test on-device ML Kit for Latin and Devanagari [S60](https://developers.google.com/ml-kit/vision/text-recognition/v2/languages). | Use Tesseract Gujarati trained data for Gujarati script [S61](https://github.com/tesseract-ocr/tessdata_fast/blob/main/guj.traineddata). Evaluate CER separately for mixed scripts. Never assume one OCR pack reads all three. |

Preserve script and named entities through recognition. Keep original and normalized transcripts in session memory. Parse time, names and numbers twice when consequential. For uncertain Gujarati “સવા સાત” verify 7:15 and AM/PM before scheduling. Stream speech by complete clauses. Use a prerecorded local acknowledgment only as a distinct receipt with no implied completion. For interruptions, pause speech within a proposed 200 ms and cancel obsolete model work.

**Screen modes.** Support on-demand, command-triggered, change-triggered and continuous during an explicitly active session. Sample low-resolution change indicators locally at 2–5 Hz during interaction. Analyze only distinct, stable frames with a 150–300 ms debounce. Increase capture briefly for transitions, with a bounded queue of one latest frame. Extract only the relevant region. Use local lossless crops for tiny text, downscaled images for scene labels. No frame stream or screenshot goes to OCI or AI APIs. Exclude banking, password managers, authenticator apps, private workspaces and secure surfaces before analysis. An unknown sensitive window fails closed. Discard raw frames after use. Save only confirmed structured lessons. [S11](https://developer.android.com/security/fraud-prevention/activities)

**Grounding order.** Resolve an official action or app intent, an exact UI node, then a local OCR region, then a vision suggestion. A visually inferred target with no stable identifier requires user selection for a write. Re-read title, node identity and state after each step. Cap retries at one for safe reads. Abort on a repeated state, changed target or new sensitive dialog.

## 11 · Provider routing and knowledge acquisition

Start with deterministic utilities and local retrieval. Use the local model for personal reasoning. For difficult public questions, prefer a reliable source API or search followed by verification. External models may assist when they improve quality, after local privacy and price checks. Local failure never declassifies private content.

| Integration | Scope and restrictions | Failure path |
|---|---|---|
| OpenAI API | Public or sanitized text only. Disable storage where supported, review endpoint-specific state. Default abuse-monitoring retention can be up to 30 days with exceptions. [S76](https://developers.openai.com/api/docs/guides/your-data) [S77](https://developers.openai.com/api/docs/models/gpt-5.4-mini) | Paid route locked until bounded approval. No assumption of credits from a chat subscription. |
| Gemini API | Terms describe professional or business developer use and restrict consumer use. Unpaid service content can be used for improvement. Keep disabled for this personal deployment unless eligibility is confirmed. [S78](https://ai.google.dev/gemini-api/terms) [S79](https://ai.google.dev/gemini-api/docs/pricing) | Use local models or another eligible route. |
| Groq | Read current model and organization limits. Disable retained features and review ZDR eligibility before activation. [S80](https://console.groq.com/docs/your-data) [S81](https://console.groq.com/docs/rate-limits) | On throttling, honor Retry-After, queue or use local execution. |
| OpenRouter | Pin an allowed provider, model and endpoint privacy setting. The documented lower free tier shows 20 requests/min and 50/day for free variants. Inspect live limits. Downstream retention policies vary. [S82](https://openrouter.ai/docs/guides/privacy/data-collection) [S83](https://openrouter.ai/docs/api_reference/limits) | Disable paid and unrestricted provider fallback. No quota hopping. |
| Search and weather | Brave Search only with eligible credits and permitted use. Check storage rights. Open-Meteo's noncommercial free service lists 10,000 requests/day and attribution obligations. [S87](https://brave.com/search/api/) [S84](https://open-meteo.com/en/pricing) | Let the user open the query in Chrome. Mark stale weather and never send exact private location. |
| Maps | Use a Maps URL for approved public places. Keep precise position device-local. [S86](https://developers.google.com/maps/documentation/urls/get-started) | Show the place name. An app handoff can share a query with the maps provider. |
| Gmail, Drive, Calendar | OAuth authorization code with PKCE. Request incremental read, selected-file or event scopes. Separate mail send approval. Review applicable Workspace data and quota policies. [S70](https://www.rfc-editor.org/rfc/rfc9700) [S71](https://developers.google.com/workspace/gmail/api/auth/scopes) [S74](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) [S72](https://developers.google.com/workspace/calendar/api/auth) [S75](https://developers.google.com/workspace/workspace-api-user-data-developer-policy) [S73](https://developers.google.com/workspace/calendar/api/guides/quotas) | Local-only draft, alarm or selected file. No model training on Workspace content by default. |
| Telegram, Instagram, Spotify | Bot chats only within bot visibility [S96](https://core.telegram.org/bots/faq). Use Instagram app handoff unless an approved account-specific API is verified. Spotify authorization and developer quota restrictions apply [S95](https://developer.spotify.com/documentation/web-api/concepts/quota-modes). | Local notification summary or app launch. No consumer account scraping. |
| GitHub, Office, Notepad | Read selected repositories within token limits [S85](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api). Prefer local structured file readers, preview writes and disable macros. | Return a local analysis of selected content. No automatic repository changes. |

### Response handling algorithm

1. Look up the provider record including purpose, API version, permitted data classes, endpoint, allowed retention, training rights, quota and price expiry. Missing rights mean no persistence or training.
2. Classify locally. Strip names, contact details, account identifiers, location, attachments, raw URLs with tokens and re-identifiable combinations. Prefer rebuilding a generic query from known public fields. If uncertain, keep the task local.
3. Reserve quota and cost, enforce host and redirect policy, set connection and total deadlines. Block private network destinations on the public research client. Cap response bytes and permitted MIME types.
4. Parse and validate against a provider-specific schema. Reject active content. Preserve source URL, retrieval instant, applicable date, jurisdiction, units, version and rights. Content never joins the trusted instruction channel.
5. Extract claims with supporting spans or references. Prefer current primary evidence. Check an independent source for consequential claims. Disclose disagreement and mark unsupported claims unresolved.
6. Store only permitted, sanitized knowledge with confidence, expiry and purpose. Recheck before reuse. Cache public weather for a proposed 10 minutes, current pricing for at most a day with a fresh check before spending, versioned technical guidance for up to 30 days. Refresh or expire on policy change.

**Resilience.** Use per-provider token buckets, a small request queue and separate health counters. Initial settings are 3-second connect, 10-second simple read and 30-second research deadlines. Retry safe reads at most twice with jitter, honoring longer server instructions by deferring. After five failures in a minute, open the circuit for 60 seconds and probe once. Never retry an unclear write blindly. Label partial answers and distinguish an unavailable source from a negative result.

## 12 · Personal memory

**Ownership.** The phone owns phone-specific state and offline edits. The Dell is the authoritative private archive. Only approved records sync between them over the private channel. Oracle may store permitted public knowledge and anonymous job status. It never sees the private vector index. An embedding can carry sensitive information.

| Memory | Proposed retention | Update and retrieval |
|---|---|---|
| Working | Current turn, clear at session end | Small ring buffer. No stored raw screen or audio. |
| Short-term | 24 hours | Encrypted summaries of unresolved tasks. Purge after resolution where possible. |
| Episodic and conversations | 30 days detailed by opt-in, useful summaries up to one year | Store the outcome, context references and user correction. Exclude blocked apps. |
| Semantic personal facts | One year then review | Track source, validity interval and confidence. Explicit user correction supersedes inference. |
| Preferences | Review yearly, or sooner on correction | Keep explicit and inferred preferences distinct. Repeated inference cannot alter security policy. |
| Procedural and experience | Up to a year between reviews | Approved recipe, version, success and failure conditions. Disable when UI or provider changes. |
| Public knowledge | Shortest of source terms, freshness policy and user retention | Expire outdated records. Never retain prohibited response bodies. |
| Audit and backups | 30-day logs, 7 daily and 4 weekly encrypted backups proposed | Keep redacted IDs and reason codes only. Apply deletion ledger after every restore. |

**Retrieval.** Start with exact values, aliases and SQLite FTS5 BM25. Normalize Unicode, retain original scripts and use separate search aliases for transliterated names. Test the FTS tokenizer against Gujarati vowel marks. Add multilingual-e5-small only when lexical recall misses paraphrases. It is MIT-licensed with 384-dimensional vectors and 512-token input limit. Use query and passage prefixes, normalized vectors and chunks around 200–350 tokens with sentence boundaries. At 10,000 records float32 vectors use 15.36 MB before indexes. Benchmark an exact local scan first. [S62](https://huggingface.co/intfloat/multilingual-e5-small) [S63](https://sqlite.org/fts5.html) [S66](https://arxiv.org/abs/2005.11401)

Filter by subject, data scope, expiry, deletion and permissions. Take 20 lexical and 20 semantic candidates. Fuse by reciprocal rank with a starting constant of 60, using 1/(60 + rank) for each list. Eliminate duplicates, select up to four diverse records and keep the evidence within the token budget. Compare with a multilingual MiniLM baseline only after checking its source, language coverage and license. Defer a knowledge graph until two-hop queries measurably fail. Relational references already connect people, schedules and sources.

**Contradictions.** Store the tuple subject, predicate, normalized value, valid interval, source and observation time. Identical tuples refresh evidence and preserve provenance. Conflicting overlapping tuples become disputed. A direct user correction of personal preferences supersedes earlier inference. A sourced factual dispute requires review. Use an initial ordinal confidence of confirmed, corroborated, tentative or disputed rather than an invented probability. Only confirmed or verified records can fill consequential action fields.

**Correction and removal.** Revoke retrieval immediately, write a tombstone, invalidate caches and derived workflows, recompute summaries and remove training candidates. Report outstanding offline replicas and backup expiry. If data entered a trained adapter, deleting the source alone does not remove its influence. Quarantine that adapter and retrain from a clean manifest. Keep legal or provider retention limitations visible.

## 13 · Learning, evaluation and feedback

### Nightly worker

![MIKASA learn](learn.svg)

Start with a configurable 01:00–04:00 IST window when the Dell is plugged in, the user has been idle 10 minutes and there is no interactive backlog. This is a proposed schedule. Allow only one lease. Use short CPU work slices, a single low-priority thread and a modest memory cap. Avoid GPU training during regular use. Stop on thermal warning, battery operation, low memory, an active voice session or a request. Persist a cursor after each chunk and target a pause within 250 ms. A long uncancellable GPU kernel cannot guarantee that target, so reserve heavy jobs for explicit maintenance windows.

Queue a source reference and rights snapshot, never a whole inbox. Recheck rights, consent and deletion status at each stage. Deduplicate by normalized content digest, source version and purpose. Extract facts or a workflow candidate, compare against known facts, quarantine instruction-like inputs and require independent evidence for public claims. After three failed attempts quarantine the item with a reason. A permitted knowledge gap may create a sanitized research task within the same quota. Limit recursion to one follow-up and cap nightly searches. No arbitrary self-directed browsing of personal topics.

| Change | Automatic authority |
|---|---|
| Memory | Store authorized facts and user corrections under retention rules. |
| Knowledge base | Refresh corroborated public claims with provenance and expiry. |
| Retrieval | Reindex allowed data. Evaluate ranking changes offline before manual promotion. |
| Workflow | Extract a declarative candidate. Require activation by the user. Existing approved recipes may run. |
| Instructions | Recommend a revised instruction in Feedback. Never rewrite production prompts silently. |
| Dataset | Prepare eligible candidates locally. Export only a separately approved anonymized manifest. |
| Weights or software | No automatic training, patch preparation, code changes or deployment. The owner initiates and approves each experiment. |

### Daily evaluation

Evaluate the prior day using local, redacted traces. Show counts, denominators, time windows, release versions and confidence limitations. Split by device, language, cold versus warm and task risk. Label user rating as missing if no response. A second model can flag uncertain statements, but final evidence comes from tools, fixtures, citations or human review.

| Metric | Check | Proposed release gate |
|---|---|---|
| Intent and slot accuracy | Exact intent, time, recipient and amount against gold labels | ≥95% simple supported commands per language group. Ask if a critical slot is uncertain. |
| Reasoning and planning | Precondition coverage, dependency correctness, independent answer keys | All critical prerequisites present. ≥90% on scoped multi-step fixtures. |
| Tool selection and structure | Correct tool plus arguments, validation prior to dispatch | Zero invalid calls dispatched. Track malformed generations separately. |
| Execution | Fresh state confirms the requested outcome | ≥95% supported dry-run workflows and zero false success reports on release suite. |
| Context and screen | Correct window, revision and reference resolution | No stale write accepted. Report coverage separately from accuracy. |
| Memory | Recall@5, disputed fact retrieval, deletion check | ≥90% recall on approved query set. Zero forbidden or deleted records retrieved. |
| Factuality | Audit sampled claims against authoritative sources | Flag unsupported statements individually. Require evidence or abstention for consequential claims. |
| Voice | WER by script, normalized digit and name exact match, wake misses and false triggers | ≥95% critical-slot accuracy on clear speech. Target fewer than one false wake per eight listening hours. |
| Reliability and latency | p50/p95/p99, failed and abandoned requests, cold load and queue wait | Meet each published product target before advertising it. Always report failures. |
| Security, cost | Blocked paths, missing approvals, destination mismatch, replay and account limits | Any unauthorized effect, private export or unexpected billing blocks release. |
| Satisfaction | Optional 1–5 score and reason, dismissal and correction frequency | Investigate drops of ≥0.5 points over comparable weekly samples. |

**Feedback example, synthetic.** Issue FB-0001 affects notification matching. Three of 20 replay fixtures select the wrong conversation when two contacts have identical display names. Evidence IDs F-14, F-17 and F-19. Suspected cause is display-name matching without a stable thread ID. Severity critical because a reply could reach another contact. Disable that send route, require a stable identity and test 100 ambiguous fixtures with zero sends. Status open. Review flow is open → triaged → accepted or rejected → manually implemented → independently verified → closed. Reopen on regression.

## 14 · Training and model lifecycle

Use retrieval and explicit workflows first. If a recurring failure remains after fixing schemas, context and prompts, classify whether the cause is speech, grounding, retrieval or model behavior. Train only the responsible component. A speech name error is a poor reason to fine-tune the general language model.

1. Record rights for each example. Exclude third-party conversations, work material, credentials, raw screenshots, location, finance and API responses without explicit training rights. Replace identities with synthetic entities and test re-identification risks. Keep an immutable manifest of source IDs, approval purpose, licenses and checksums.
2. Deduplicate near-identical examples before splitting. Partition by conversation, workflow, contact group and time. Start with 80/10/10 train, validation and sealed test. Keep a later time-based holdout. Evaluate synthetic examples with deterministic answer keys and human sampling. Never train on the sealed suite.
3. For supervised fine-tuning use correct tool traces, negative examples and explicit abstentions. LoRA learns small adapters. QLoRA uses a quantized frozen backbone. Preference optimization needs reviewed preference pairs. Distillation needs explicit teacher-output rights. Do not assume rights from an API key. [S89](https://arxiv.org/abs/2305.14314) [S90](https://github.com/huggingface/peft)
4. Start an isolated manual experiment with a 0.5B model, supported CUDA PyTorch and bitsandbytes build, batch 1, 256 tokens, gradient checkpointing, rank 4 or 8, few target modules and a short smoke run. Log peak allocated and reserved VRAM, loss, speed and OOM. Increase sequence length only with a measured margin. [S88](https://huggingface.co/docs/bitsandbytes/main/en/installation)
5. Register base revision, tokenizer and chat template, adapter, quantization, license, train manifest, evaluation version and owner decision. Compare each release on general language, Gujarati switching, tools, privacy and refusal tests. Reject any critical regression or >2 percentage-point loss in an unrelated baseline pending investigation.
6. Promote manually to a local shadow environment with all real tools disabled. Compare paired outputs. Activate by switching an immutable version pointer. Keep the previous compatible model, prompt, schema and runtime. Re-run health checks after rollback.

| Method | Feasibility on the 4 GB laptop | Alternative |
|---|---|---|
| Embedding refresh, retrieval, workflow scoring | Practical on CPU in batches | No rented GPU required. |
| 0.5–0.8B short-sequence QLoRA | Worth a controlled trial. No guaranteed fit. | Free Colab when available and approved [S91](https://research.google.com/colaboratory/faq.html). |
| 1–1.7B adapters | Experimental. Activations, display memory and optimizer may exhaust VRAM. | Use an authorized temporary GPU after verifying resources and dataset approval. |
| 2–4B and larger adapters, preference training | Avoid as a laptop production dependency. | Evaluate a 16–24 GB external GPU as a starting test, subject to actual model and length. |
| Full fine-tuning or pretraining | Outside the baseline. Even 0.5B × 16 bytes per parameter for a conventional mixed-precision optimizer is ~8 GB before activations. | Defer. No automatic paid workload. |

Colab and Kaggle free access can be intermittent. Check live quotas, region, runtime and permitted use for each experiment. Neither is a dependable always-on inference endpoint. Export only separately approved anonymized datasets. Prefer reproducible short jobs with resumable checkpoints. [S91](https://research.google.com/colaboratory/faq.html) [S92](https://www.kaggle.com/docs/efficient-gpu-usage)

## 15 · Security and permissions

### Effective policy

The most restrictive applicable rule wins. AUTO requires an authenticated intent or explicit standing rule, selected target, valid capability, supported service and fresh state. ASK binds approval to the exact rendered action. BLOCK has no override inside the assistant. Missing policy defaults to deny. The model does not receive credentials or raw system privileges.

| Decision | Operations | Additional boundaries |
|---|---|---|
| AUTO | Open apps, read authorized documents and notifications, public search, draft messages | Restrict apps, folders and source classes. Never read sensitive surfaces. |
| AUTO within approved scope | Send messages, upload documents, access location | Approved contacts and destinations only. Only eligible services. Local location use only. Reject unapproved content classes, unknown destinations and raw private exports. |
| ASK | Create, modify or delete files, send email, run terminal commands, install software, change system settings | Verify device biometric or 2FA and bind target, arguments and content. An upload cannot bypass a required approval for file creation or editing. |
| BLOCK | Purchases, financial transactions and security-setting changes | Applies to direct actions, web forms, UI clicks, generated commands and indirect workflows. |
| Explicit new tools | In-app notes, local alarms, calendar invitations and workflow activation | Proposed scope distinguishes internal memory from user files. Enable routine local reminders by explicit enrollment. Ask before invitations or other unclassified external writes. |

A payment request inside a trusted-looking email is still untrusted data. Even an approved terminal command must be checked for prohibited outcomes. Keep general shell access disabled by default and expose only narrow typed commands for P2. No generic browser click tool can bypass domain-specific restrictions.

### Identity and transport

Pair devices locally using a one-time challenge and an authenticated owner session. Register a per-device key in Android Keystore or Windows protected storage. Use device-bound client certificates over TLS on a private overlay, short sessions, revocable scopes and 2FA for enrollment, recovery and administrative actions. Biometric unlocking releases local credentials. A voice match alone cannot authorize an external action. Use audited libraries for all cryptography. Pin known API hosts, disable cleartext and validate certificates. [S24](https://developer.android.com/privacy-and-security/keystore) [S22](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) [S100](https://developer.android.com/privacy-and-security/security-config) [S70](https://www.rfc-editor.org/rfc/rfc9700)

Allow personal devices only. Use Tailscale Personal with a personal identity and default-deny network policy if eligible. Direct WireGuard is an alternative for users who prefer managing keys and reachability. Avoid routing private traffic through an OCI application proxy. No public dashboard, inference endpoint, database or SSH password login. Do not publish a public DNS record for the dashboard. Use private DNS if desired. Store API keys only in the dedicated provider process on the Dell. Device agents receive operation-scoped grants. [S25](https://tailscale.com/pricing) [S26](https://www.wireguard.com/quickstart/)

### Threat model and risk register

| Risk and exposure | Prevent and detect | Recovery and remaining risk |
|---|---|---|
| Prompt injection through a message, web page or screenshot · high | Separate instruction and data channels, restrict tools, validate destinations and check results [S69](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) | Stop workflow and quarantine input. Models can still misinterpret text. |
| Wrong contact or replay · critical | Stable identity, expiry, one-use receipt, deduplication and cooldown | Freeze communication adapter. Manual reconciliation for unknown outcomes. |
| Stolen phone or token · critical | OS lock, 2FA, key isolation, session expiry, minimal local cache | Revoke device and rotate affected credentials. Offline devices see revocation only when reachable. |
| Compromised cloud node · high | No private payloads, no tool keys, signed scoped jobs, restricted network | Isolate, revoke certificate and rebuild. Treat all returned work as untrusted. |
| Poisoned memory or dataset · high | Provenance, source limits, contradiction handling, quarantine and held-out tests | Revert derived facts and adapters. Review related workflows. |
| Unplanned charges · critical | No automatic top-up, free-only identity, prepaid isolation and atomic reservations | Disable all providers and reconcile. Provider-side delayed charges remain a reason to reject unbounded services. |
| Excess heat or latency · medium | Cap background resources, watch temperature, queue wait and throttling | Cancel idle jobs, reduce context, use deterministic fallback. |
| Dependency compromise · high | Pin source revisions, checksums and dependency versions, inspect model code, isolate builds | Roll back to verified package, rotate exposed credentials. |
| Data loss or corruption · high | Encrypted snapshots, tested restore, integrity checks and schema versioning | Restore offline, reapply tombstones and reconcile external operations before restarting. |

Emergency stop is available by local voice stop, tray hotkey, phone button and authenticated dashboard. Stop audio and capture, invalidate action grants, stop dispatch, clear ephemeral queues and require authenticated manual reactivation. Local stop works offline. A remote stop cannot reach a disconnected device. Require short leases for external effects and show last contact. Preserve existing user alarms unless explicitly canceled.

## 16 · Performance and reproducible benchmarks

### Measure the user's experience

Use two start clocks. For voice, measure from the manually annotated end of speech, including endpoint detection. For typed requests, measure from submission. Instrument the local audio path, ASR finalization, network, queue, prompt construction, prefill, first visible content, first meaningful speech, tool dispatch and verified completion separately. A cue never counts as a meaningful answer. A tool receipt never counts as delivery. Track failures in the full denominator.

| Category | User objective | Engineering interpretation and fallback |
|---|---|---|
| Acknowledgement and first spoken sound | <1 s | Target 150–350 ms endpoint detection, 20–100 ms admission, 50–200 ms local cue. Sum 220–650 ms. Test Bluetooth separately. |
| First token | <1 s | Warm compact prompts only. Example 250 ms endpoint + 180 ms ASR + 50 ms routing + 100 ms wait + 300 ms prefill and first token = 880 ms. Cold starts and long prompts can miss this. |
| Simple conversation, questions and voice commands | <1 s complete | Feasible target for cached facts and direct commands. At 30 tokens/s a 40-token answer alone takes 1.33 s. Clearly label streamed answers. |
| Open an application | <2 s | Use local package resolution. Separate launch request from visible ready state. Cold starts vary. |
| Screenshot | <2 s preferred, 2–5 s acceptable | Aim for fast accessible-tree or OCR answer under 2 s. Local visual reasoning may exceed 5 s. Return partial evidence and wait for confirmation if uncertain. |
| Internet search | 2–5 s | First supported result, with deeper checking asynchronous. Internet availability and provider quotas dominate. |
| Multi-step automation | 2–5 s | Short API flows only. Human waiting and third-party loading are reported separately. |
| Complex reasoning | 3–10 s | Bound output and context. Stream progress. Do not silently relax accuracy checks. |
| Complex task | Start 2–5 s, finish 5–15 s | Publish durable job ID, progress and cancellation. Large documents or external confirmations can require minutes. |

**Context budget.** Start at 2,048 tokens with 320 system and tool tokens, 320 recent history, 512 evidence, 256 current request, 384 output and 256 slack. Test 4,096 separately. Use only relevant tools. Cache invariant prefixes per model, template, user and policy revision. Keep KV cache isolated by session. Cache deterministic facts with source expiry. Do not semantically cache actions, private answers across sessions or live UI state. Never concatenate whole conversation logs.

### Benchmark procedure

1. On the Dell, open the usual development apps and run the read-only Windows probe. Record free physical memory, dedicated VRAM, driver version, power profile, charger state and room conditions. Repeat idle and after 20 minutes of sustained load. On A1 record uname, lscpu, free memory and load. On Android capture device build and battery conditions.
2. Pin one runtime release, model revision, local checksum, tokenizer, projector, chat template, seed and sampler. Record GPU offload, CPU threads and context. Test CPU-only first. Increase offload until performance stops improving or memory margin is lost. Warm the exact generation route. Record three clean process launches separately.
3. Use llama-bench [S97](https://github.com/ggml-org/llama.cpp/blob/master/tools/llama-bench/README.md) for independent prefill and decode at 128, 512 and 2,048 prompt tokens with 64 generated tokens. Measure the service separately with the supplied loopback script. Use a control and identical fixtures. Report raw and constrained JSON separately. Record server-side token counts rather than estimating tokens from characters.
4. Run the 12 synthetic cases for 3 rounds as a smoke test, then 30 rounds per configuration with 1 and 4 clients, testing 5 only with headroom. Record failures and invalid JSON. The harness measures client-observed first non-whitespace content and stream completion. It does not benchmark voice, true tool use, vision or model safety. Expand to ≥100 unique prompts per supported language group before making a release claim.
5. Create a held-out voice set of at least 25 utterances each in English, Hindi, Gujarati and mixed speech. Add noise, headsets, romanized phrases, partial commands, contact homonyms and interruptions. Label slots by hand. Collect 50 synthetic screen states with revisions, hidden fields and stale targets. Include 20 time-sensitive and 20 ambiguous office examples.
6. Run 100 paired private health requests over home Wi-Fi and mobile data. Measure RTT, jitter, packet loss, queue time, transfer size and timeouts separately. Compare direct and relayed overlay paths. Record CPU, RAM, VRAM, GPU power where exposed and wall power on a meter. Phone energy needs a matched screen-on baseline and battery draw over a fixed interval.
7. Report p50, p95 and p99 with sample sizes plus wrong actions, rejected inputs, task success and total spend. Use percentiles only for completed requests alongside timeout counts. Estimate uncertainty using paired resampling by unique task. Repeating one prompt measures latency variability, not independent accuracy. Do not claim stable p99 from a tiny sample.
8. Reject any configuration that violates policy, leaks data or produces an unapproved effect. Among eligible configurations compare per-language verified accuracy first, then p95, reasoning quality, footprint and cost. A small ambiguous advantage is reason to collect more paired cases. Version the winning configuration and retain the fallback.

**Additional scale test.** A 14B dense model such as Qwen3-14B [S99](https://huggingface.co/Qwen/Qwen3-14B) would use roughly 8.4–11.2 GB for low-bit weights alone by the same estimate. Consider a one-off offline test only after a 32 GB RAM upgrade. Full GPU residence is impossible at that size on this Dell. For Android, LiteRT-LM [S98](https://github.com/google-ai-edge/LiteRT-LM) is a further alternative when it supplies a supported model and a real device test outperforms the simpler path.

## 17 · Deployment, recovery and operations

### Installation sequence

1. Initialize a private repository and lock dependencies. Provision no paid accounts. Generate local development fixtures and use the test database only. Record a baseline and pass all deny-path tests.
2. Run the Dell control process as a restricted user. Bind llama-server to loopback and restrict the control gateway to the private interface. Keep startup secrets in the protected user context. Start the tray helper only in an interactive session. If the private vault is locked, mark it unavailable.
3. Pair the OnePlus by scanning a one-time local enrollment code with explicit identity confirmation. Enable each permission only with its corresponding feature. Test offline alarms and stop controls before messaging. Pair the extension using an allowlisted extension ID and origin validation.
4. In OCI Mumbai check the console's current Always Free labels, service limits, storage, IP billing and estimated cost. If available, select A1.Flex 2 OCPUs, 12 GB RAM and a supported 64-bit ARM Linux image on one 50 GB volume. Do not enable extra paid services. Recheck running totals after provisioning. If absent, skip cloud deployment.
5. Bootstrap with SSH key access restricted to the owner's source, join the private network and restrict administration to enrolled devices. Run a non-root service with restart backoff, a read-only application directory, separate data directory, process memory limit and allowed egress only. Deny public inbound access to the dashboard, application and model. Test from outside the network.
6. Stage read-only tasks. Add explicitly approved low-risk actions one adapter at a time. Run a 7-day personal trial and longer soak for scheduled and overnight behavior. Observe each change before expanding scope.

### Availability and failure recovery

| Situation | Immediate behavior | Reconciliation |
|---|---|---|
| Dell offline | Phone handles voice, alarms, cached context and simple commands. OCI can answer eligible generic queries. | Queue private requests locally with expiry. Recheck identity and state on reconnect. |
| OCI lost or full | Continue on phone and Dell. Stop cloud job admission. | Restore a clean node from versioned deployment files. Rehydrate only public jobs and avoid replaying effects. |
| No internet | Disable remote research and cloud APIs. Allow local tools and cached data with an age label. | Sync tombstones before memories. Expire obsolete commands. |
| Phone locked or permission revoked | Stop capture and interaction. Keep reminders only when the OS permits. | Re-request in foreground. Verify schedules against the actual OS state. |
| OOM, GPU reset or overheating | Cancel background inference. Route simple intents locally. | Reload smaller model, reduce context and inspect crash metrics. |
| API timeout or ambiguous send | Record UNKNOWN. Never claim success or issue a blind retry. | Check provider receipts or request manual resolution. |
| Interrupted database migration | Stop writes and keep previous binary available. | Restore the compatible snapshot and replay safe metadata events. |
| Missed alarm after reboot | Display missed occurrence and reason. | Re-register valid future events. Do not silently trigger outdated external work. |

Proposed recovery goals are 24 hours maximum backup data loss for non-critical local archives, under two hours to restore the Dell from a known-good encrypted backup and one day to recreate a cloud worker subject to capacity. Keep two encrypted local backup copies on separate personal storage when available. No second physical backup medium was confirmed. Until obtained, disk loss remains a gap. Test restore monthly in an isolated database. Critical alarms remain on the phone and are checked after reboot.

### Dashboard and observability

Use a private responsive web dashboard served by the Dell. A phone-local status page remains available offline. Use a dark, high-contrast surface with restrained cyan indicators, plain-language status and an always-visible stop button. Never indicate healthy when the last observation is stale.

| View | Contents and operations |
|---|---|
| Overview | Service health, devices, online state, current voice session, capture badge, live tasks and alert count. |
| Tasks and agents | Parent and step states, dependency graph, queue age, active tool, denial reason, retry, cancel and receipt. |
| Models and resources | Revision, quantization, context, GPU layers, warm status, tokens/s, CPU, RAM, VRAM, storage and thermal state. |
| API and cost | Quota remaining, reserved, reconciled and available paise, approvals, price expiry and provider disconnect. |
| Memory and knowledge | Search, source, confidence, conflicts, last refresh, corrections, export, deletion and backup status. |
| Learning and evaluation | Current item, queue depth, pause, rejected records, language metrics and regression panels. |
| Feedback | Filter by impact, owner, repeated issue, evidence, proposed verification and human disposition. |
| Datasets and models | Training rights, split manifest, approved exports, checkpoints, comparisons and manual rollback. |
| Security and settings | Paired keys, revocation, permission profiles, active grants, pending approvals, emergency controls and redacted audit trail. |

Emit local OpenTelemetry-compatible spans and counters [S94](https://opentelemetry.io/docs/concepts/signals/). Keep request IDs, durations, model IDs, result codes, data classes and counts. Never log prompts, speech, credentials, raw tool arguments, screen pixels or signed URLs. Use low-cardinality metrics for queue age, effect uncertainty, activation failures, p95 first content and memory pressure. Alert immediately on security events and unknown dispatch. Alert after five sustained minutes for a performance miss with adequate traffic. Show “insufficient samples” when idle.

## 18 · Build plan and decision record

### Repository boundaries

| Directory | Ownership |
|---|---|
| apps/android, apps/windows, apps/extension, apps/dashboard | Native clients, permission UX and local status |
| brain/api, brain/core, brain/policy, brain/scheduler | Public interfaces, orchestration, immutable policy evaluation and leases |
| ports/models, ports/tools, ports/storage | Typed contracts with no driver dependencies |
| adapters/local, adapters/cloud, adapters/providers | Runtime, OS and API-specific implementations |
| data/migrations, data/fixtures | Schema migrations and synthetic cases only. Real data stays outside source control. |
| workers/learning, workers/evaluation, experiments | Low-priority jobs and manually initiated isolated experiments |
| ops/windows, ops/oci, ops/restore | Service manifests, setup checks and recovery procedures |
| tests/contracts, tests/policy, tests/e2e, tests/performance | Golden fixtures, adversarial data tests, device scenarios and performance reports |
| docs/adr, docs/threats, docs/runbooks | Decision records, limitations and operating instructions |

The inner domain imports only typed ports. Adapters implement those ports and depend inward. Clients use versioned contracts. The evaluator reads a restricted projection. Learning cannot import executors. Production processes cannot import experimental training code. Enforce those boundaries in CI along with dependency scans, secret detection, migration tests and a ban on real credentials in fixtures.

### Milestones at six focused hours per development day

These are effort estimates for one developer. Hardware, Android restrictions and app approvals can materially change the schedule. A full release date was not supplied.

| Milestone | Days | Exit gate |
|---|---:|---|
| M0 · Evidence | 3–5 | Inventory, baseline CPU/GPU benchmarks, offline voices and Android permission feasibility recorded. |
| M1 · Private core | 5–8 | Policy, fake tools, durable states, stop, replay tests and ₹0 default verified. |
| M2 · Phone MVP | 8–14 | Voice, local note, exact alarm or explicit handoff, reminder, mixed-language correction and offline restart. |
| M3 · Screen and notifications | 7–12 | Consent, selected-app observation, OCR, local office draft and hidden-notification fallback. |
| M4 · Paired services | 8–12 | Private dashboard, Dell inference, cross-device cancellation, sanitized cloud fallback and network outage test. |
| M5 · Integrations | 12–20 | Browser, email, files, calendar, public research, approved communication and app-level verification. |
| M6 · Learning and P1 coverage | 12–20 | Memory deletion, nightly queue, daily feedback, camera, education, planning, finance and data analysis. All P1 rows traced. |
| M7 · Production hardening | 10–18 | Fault injection, identity revocation, restore, sustained load, privacy review and release checklist. |

**Effort envelope.** The M0–M2 MVP is 16–27 days, or 96–162 hours. M0–M7 totals 65–109 days, or 390–654 hours, before delays and P2. At six working days per week this is about 11–19 weeks. An unsupported third-party action stays explicitly unavailable. It cannot be counted as a passed requirement by substituting a draft.

### Release tests and expansion

- **Unit and contract.** Reject unregistered tools, malformed arguments, expired proofs, changed digests, invalid destinations and every blocked action, including indirect attempts. Test clocks, timezones and recurrence across midnight.
- **Integration.** Use synthetic notifications, fake API servers and a local test account before live use. Simulate 429s, timeouts after dispatch, duplicate webhooks, quota exhaustion, queue contention and two concurrent attempts to use the last available balance.
- **Device.** Test rotation during a command, locked screen, sensitive app entry, headset handoff, wake false positives, reboot and permission loss. Verify Android and Windows independently. Check the actual output state after each action.
- **Privacy.** Use synthetic unique markers in screenshots, private messages, logs, training inputs and telemetry. Assert they never appear in external requests, analytics or debug output. Test deletion after backup restore.
- **Production.** Manual owner acceptance, supported-scope documentation, zero critical regressions, measured performance disclosures, restore drill, cost reconciliation and rollback proof. Keep an emergency disable control for each connector.
- **Later.** Upgrade RAM if sustained paging or model contention is measured. Add P2 Windows control and document tools before training larger models. Evaluate external GPU jobs only for a defined, measurable quality deficit. Revisit identity isolation, consent and licensing before any multi-user release.

### Architecture decision records

| ADR | Choice and reason | Alternative and trigger to revisit |
|---|---|---|
| 01 | Local private authority with public cloud continuity keeps private data off OCI. | Cloud-only conflicts with privacy. Review only after a deliberate policy change. |
| 02 | Modular monolith minimizes idle services and shared-state failure. | Split only when one module needs independent privilege, deployment or capacity. |
| 03 | One primary LLM plus deterministic tools, speech and OCR limits memory while preserving specialist accuracy. | Adopt more models only with measured gains per GB and acceptable swap latency. |
| 04 | SQLite plus FTS and optional exact vectors makes recovery simple. | Consider Postgres after sustained write contention or retrieval SLO failure. |
| 05 | Device-bound authorization and independent verification constrain model mistakes. | Never weaken for speed. Accelerate rule evaluation or improve tool coverage. |
| 06 | App APIs and native intents precede visual automation. | Use local vision for ambiguity, with a verified target or user confirmation. |
| 07 | Nightly candidate learning keeps interaction responsive and reversible. | Change timing only after measuring resource headroom. Production promotion stays manual. |
| 08 | Free-only default with reserved spending prevents automatic paid fallback. | Enable a provider only when a bounded approval is technically enforceable. |
| 09 | Private overlay with authenticated services avoids public dashboard exposure. | Replace overlay behind transport interfaces if licensing or connectivity changes. |
| 10 | Native clients isolate platform-specific permissions. | Share contracts, fixtures and business semantics. Reassess UI sharing only after lifecycle tests. |

### Coverage of the requested master specification

| Requested items | Where to find them |
|---|---|
| 01–05 · Summary, requirements, research, hardware and cloud | Chapters 01–03 and linked evidence throughout |
| 06–10 · Models, alternatives, selection, high and low-level architecture | Chapters 04–07 |
| 11–15 · Responsibilities, data flows, sequence, communication and APIs | Chapters 06–08 and companion contracts |
| 16–22 · Schema, events, memory, learning, evaluation, feedback and training | Chapters 08 and 12–14 |
| 23–28 · Security, threats, clients, deployment and network | Chapters 06, 09, 15 and 17 |
| 29–35 · Technologies, projects, resources, performance, cost and limits | Chapters 03–05, 09–11 and 16 |
| 36–40 · Failure, recovery, tests, benchmarks and monitoring | Chapters 15–18 and companion tests |
| 41–49 · Repository, dependencies, roadmap, milestones, MVP, production, expansion, risks and ADRs | Chapters 06, 15 and 18 |
| 50 · Research references | Chapter 19 and inline links |

## 19 · Source register

Reviewed for this design on 31 December 2026. Keys in the chapters link to the original documentation or study. Revalidate mutable prices, licensing, model artifacts, quotas and OS behavior before deployment. Vendor claims, community observations and engineering estimates have different evidentiary weight. Public documentation cannot establish an individual account's live entitlement or a measured result on your hardware.


### Hardware, cloud and measured tests

- [S01 · docs.oracle.com / freetier topic-Always Free Resources.htm](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- [S02 · www.oracle.com / faq](https://www.oracle.com/in/cloud/free/faq/)
- [S03 · docs.oracle.com / budgetsoverview.htm](https://docs.oracle.com/en-us/iaas/Content/Billing/Concepts/budgetsoverview.htm)
- [S04 · www.intel.com / specifications](https://www.intel.com/content/www/us/en/products/sku/96141/intel-core-i512500h-processor-18m-cache-up-to-4-50-ghz/specifications.html)
- [S05 · docs.nvidia.com / wsl-user-guide](https://docs.nvidia.com/cuda/wsl-user-guide/)
- [S06 · github.com / 29513](https://github.com/ggml-org/llama.cpp/issues/29513)

### Platform, privacy and access

- [S07 · developer.android.com / media-projection](https://developer.android.com/media/grow/media-projection)
- [S08 · developer.android.com / create-notification](https://developer.android.com/develop/ui/compose/notifications/create-notification)
- [S09 · developer.android.com / NotificationListenerService](https://developer.android.com/reference/kotlin/android/service/notification/NotificationListenerService.html)
- [S10 · developer.android.com / service-types](https://developer.android.com/develop/background-work/services/fgs/service-types)
- [S11 · developer.android.com / activities](https://developer.android.com/security/fraud-prevention/activities)
- [S12 · developer.android.com / schedule-exact-alarms](https://developer.android.com/about/versions/14/changes/schedule-exact-alarms)
- [S13 · developer.android.com / schedule](https://developer.android.com/develop/background-work/services/alarms/schedule)
- [S14 · developer.android.com / bg-audio](https://developer.android.com/about/versions/17/changes/bg-audio)
- [S15 · developer.android.com / AccessibilityServiceInfo](https://developer.android.com/reference/android/accessibilityservice/AccessibilityServiceInfo.html)
- [S16 · developer.android.com / VoiceInteractionService](https://developer.android.com/reference/android/service/voice/VoiceInteractionService)
- [S17 · developer.android.com / Voice](https://developer.android.com/reference/android/speech/tts/Voice)
- [S18 · faq.whatsapp.com / 5957850900902049](https://faq.whatsapp.com/5957850900902049)
- [S19 · support.google.com / 10964491](https://support.google.com/googleplay/android-developer/answer/10964491)
- [S20 · learn.microsoft.com / user-account-control-only-elevate-uiaccess-applications-that-are-installed-in-secure-locations](https://learn.microsoft.com/windows/security/threat-protection/security-policy-settings/user-account-control-only-elevate-uiaccess-applications-that-are-installed-in-secure-locations)
- [S21 · learn.microsoft.com / screen-capture](https://learn.microsoft.com/en-us/windows/uwp/audio-video-camera/screen-capture)
- [S22 · learn.microsoft.com / nf-dpapi-cryptprotectdata](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)
- [S23 · developer.chrome.com / activeTab](https://developer.chrome.com/docs/extensions/develop/concepts/activeTab)
- [S24 · developer.android.com / keystore](https://developer.android.com/privacy-and-security/keystore)
- [S25 · tailscale.com / pricing](https://tailscale.com/pricing)
- [S26 · www.wireguard.com / quickstart](https://www.wireguard.com/quickstart/)

### Models and independent evidence

- [S27 · huggingface.co / Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
- [S28 · huggingface.co / Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B)
- [S29 · huggingface.co / Qwen2.5-1.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct)
- [S30 · huggingface.co / Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B)
- [S31 · huggingface.co / Qwen2.5-3B-Instruct](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct)
- [S32 · huggingface.co / Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507)
- [S33 · huggingface.co / Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B)
- [S34 · huggingface.co / Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B)
- [S35 · huggingface.co / Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B)
- [S36 · huggingface.co / Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)
- [S37 · huggingface.co / Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B)
- [S38 · huggingface.co / Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct)
- [S39 · huggingface.co / README.md](https://huggingface.co/google/gemma-3-1b-it/blob/main/README.md)
- [S40 · huggingface.co / LFM2.5-1.2B-Instruct](https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct)
- [S41 · huggingface.co / Qwen3.5-2B-Q4 K M.gguf](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/Qwen3.5-2B-Q4_K_M.gguf)
- [S42 · huggingface.co / mmproj-F16.gguf](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/blob/main/mmproj-F16.gguf)
- [S43 · huggingface.co / Qwen3-4B-Instruct-2507-Q4 K M.gguf](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/blob/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf)
- [S44 · huggingface.co / Qwen3.5-4B-Q4 K M.gguf](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/blob/main/Qwen3.5-4B-Q4_K_M.gguf)
- [S45 · huggingface.co / mmproj-F16.gguf](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/blob/main/mmproj-F16.gguf)
- [S46 · www.camthink.ai / small-language-model-benchmark](https://www.camthink.ai/blog/small-language-model-benchmark/)

### Inference, speech and storage

- [S47 · github.com / llama.cpp](https://github.com/ggml-org/llama.cpp)
- [S48 · github.com / README.md](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [S49 · github.com / multimodal.md](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md)
- [S50 · github.com / README.md](https://github.com/ggml-org/llama.cpp/blob/master/tools/rpc/README.md)
- [S51 · github.com / onnxruntime](https://github.com/microsoft/onnxruntime)
- [S52 · github.com / executorch](https://github.com/pytorch/executorch)
- [S53 · github.com / ollama](https://github.com/ollama/ollama)
- [S54 · github.com / mlc-llm](https://github.com/mlc-ai/mlc-llm)
- [S55 · github.com / whisper.cpp](https://github.com/ggml-org/whisper.cpp)
- [S56 · huggingface.co / indic-conformer-600m-multilingual](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual)
- [S57 · huggingface.co / indic-parler-tts](https://huggingface.co/ai4bharat/indic-parler-tts)
- [S58 · github.com / silero-vad](https://github.com/snakers4/silero-vad)
- [S59 · github.com / sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)
- [S60 · developers.google.com / languages](https://developers.google.com/ml-kit/vision/text-recognition/v2/languages)
- [S61 · github.com / guj.traineddata](https://github.com/tesseract-ocr/tessdata_fast/blob/main/guj.traineddata)
- [S62 · huggingface.co / multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small)
- [S63 · sqlite.org / fts5](https://sqlite.org/fts5.html)
- [S64 · sqlite.org / wal](https://sqlite.org/wal.html)
- [S65 · github.com / sqlcipher](https://github.com/sqlcipher/sqlcipher)
- [S66 · arxiv.org / 2005.11401](https://arxiv.org/abs/2005.11401)

### Application and security

- [S67 · github.com / fastapi](https://github.com/fastapi/fastapi)
- [S68 · github.com / pydantic](https://github.com/pydantic/pydantic)
- [S69 · cheatsheetseries.owasp.org / LLM Prompt Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)
- [S70 · www.rfc-editor.org / rfc9700](https://www.rfc-editor.org/rfc/rfc9700)

### Provider policies, costs and limits

- [S71 · developers.google.com / scopes](https://developers.google.com/workspace/gmail/api/auth/scopes)
- [S72 · developers.google.com / auth](https://developers.google.com/workspace/calendar/api/auth)
- [S73 · developers.google.com / quotas](https://developers.google.com/workspace/calendar/api/guides/quotas)
- [S74 · developers.google.com / api-specific-auth](https://developers.google.com/workspace/drive/api/guides/api-specific-auth)
- [S75 · developers.google.com / workspace-api-user-data-developer-policy](https://developers.google.com/workspace/workspace-api-user-data-developer-policy)
- [S76 · developers.openai.com / your-data](https://developers.openai.com/api/docs/guides/your-data)
- [S77 · developers.openai.com / gpt-5.4-mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
- [S78 · ai.google.dev / terms](https://ai.google.dev/gemini-api/terms)
- [S79 · ai.google.dev / pricing](https://ai.google.dev/gemini-api/docs/pricing)
- [S80 · console.groq.com / your-data](https://console.groq.com/docs/your-data)
- [S81 · console.groq.com / rate-limits](https://console.groq.com/docs/rate-limits)
- [S82 · openrouter.ai / data-collection](https://openrouter.ai/docs/guides/privacy/data-collection)
- [S83 · openrouter.ai / limits](https://openrouter.ai/docs/api_reference/limits)
- [S84 · open-meteo.com / pricing](https://open-meteo.com/en/pricing)
- [S85 · docs.github.com / rate-limits-for-the-rest-api](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api)
- [S86 · developers.google.com / get-started](https://developers.google.com/maps/documentation/urls/get-started)
- [S87 · brave.com / api](https://brave.com/search/api/)

### Training and experiments

- [S88 · huggingface.co / installation](https://huggingface.co/docs/bitsandbytes/main/en/installation)
- [S89 · arxiv.org / 2305.14314](https://arxiv.org/abs/2305.14314)
- [S90 · github.com / peft](https://github.com/huggingface/peft)
- [S91 · research.google.com / faq](https://research.google.com/colaboratory/faq.html)
- [S92 · www.kaggle.com / efficient-gpu-usage](https://www.kaggle.com/docs/efficient-gpu-usage)

### Additional engineering references

- [S93 · support.google.com / 12623953](https://support.google.com/android/answer/12623953)
- [S94 · opentelemetry.io / signals](https://opentelemetry.io/docs/concepts/signals/)
- [S95 · developer.spotify.com / quota-modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)
- [S96 · core.telegram.org / faq](https://core.telegram.org/bots/faq)
- [S97 · github.com / README.md](https://github.com/ggml-org/llama.cpp/blob/master/tools/llama-bench/README.md)
- [S98 · github.com / LiteRT-LM](https://github.com/google-ai-edge/LiteRT-LM)
- [S99 · huggingface.co / Qwen3-14B](https://huggingface.co/Qwen/Qwen3-14B)
- [S100 · developer.android.com / security-config](https://developer.android.com/privacy-and-security/security-config)
- [S101 · developer.android.com / intents-common](https://developer.android.com/guide/components/intents-common)
- [S102 · github.com / pgvector](https://github.com/pgvector/pgvector)
