---
name: mikasa-voice-vision
description: "Evaluate local speech, wake, OCR or screen grounding on MIKASA"
---

# Evaluate local speech, wake, OCR or screen grounding on MIKASA

Start with reference/kit/MIKASA.md §06,10, consent and labeled synthetic fixtures.

1. Start local VAD with 20 ms frames. Preserve original scripts and names. Test offline TTS, echo and interruption.
2. Prefer accessible nodes, then local OCR. Match same-app utterance and revision within 500 ms and reacquire before action.
3. Report per-language WER, CER, critical slots, wake errors, pause latency and battery versus baseline. Check raw buffer disposal.

Return language and grounding results with failure cases.

**On failure**

Stop on stale or sensitive windows. Use tap-to-talk or ask for selection.
