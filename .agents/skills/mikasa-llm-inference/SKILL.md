---
name: mikasa-llm-inference
description: "Select a MIKASA local model or change llama.cpp routing"
---

# Select a MIKASA local model or change llama.cpp routing

Start with reference/kit/MIKASA.md §05 and 16, reviewed checksums and GPU slot.

1. Start Qwen2.5-1.5B text control and Qwen3.5-2B Q4_K_M separately with 2048 context and thinking off. Check template and flags.
2. Reserve input, evidence and output budgets. Validate tool JSON and semantics before policy. Compare 4B and vision separately only with margin.
3. Score Gujarati, Hindi, English and mixed abstentions, memory peaks and p95. Test deterministic offline fallback.

Return versioned route, evidence and fallback.

**On failure**

Unload on pressure or invalid artifacts. Never route private failures externally.
