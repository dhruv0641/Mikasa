# M0-02 · Public model and runtime manifest

**Status:** source manifest reviewed; no model candidate selected. No runtime, GGUF, projector or other model artifact was downloaded, built or executed. Hashes below are public Hugging Face LFS metadata and must be checked against downloaded bytes before use.

## Runtime candidate

| Item | Source evidence |
|---|---|
| Release | [llama.cpp v1.2.0](https://github.com/ggml-org/llama.cpp/releases/tag/v1.2.0), published 2026-12-16 |
| Target commit | `7b923e60af99239b876f33c192b736623ab573cf` |
| Annotated tag object | `d05926e610eaa78888e7ef07e34e8c2d3faa8a6c` |
| License | MIT, from the pinned source [LICENSE](https://github.com/ggml-org/llama.cpp/blob/v1.2.0/LICENSE) |
| Model families | Pinned source includes qwen2, qwen3, qwen35 and gemma3 implementations. The pinned Gemma 3 guide says the 1B model has no vision support. |
| Platform claims | Published Windows x64/arm64 CPU and CUDA build procedures, Linux AArch64 KleidiAI support, and Android arm64-v8a/NDK documentation. Actual Dell driver and OnePlus compatibility remain unmeasured. |

## Candidate artifacts

The official model revision and license are separate from third-party GGUF conversion metadata. Model cards describe published context limits, not usable local context or measured quality.

| Candidate | Official revision and license | GGUF repository revision | Q4_K_M filename, bytes, LFS SHA-256 |
|---|---|---|---|
| Qwen2.5-0.5B-Instruct | `7ae557604adf67be50417f59c2c2f167def9a775`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) | Bartowski `41ba88dbac95fed2528c92514c131d73eb5a174b` | `Qwen2.5-0.5B-Instruct-Q4_K_M.gguf`, 397808192 bytes, `6eb923e7d26e9cea28811e1a8e852009b21242fb157b26149d3b188f3a8c8653` |
| Qwen3-0.6B | `c1899de289a04d12100db370d81485cdf75e47ca`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen3-0.6B) | Unsloth `50968a4468ef4233ed78cd7c3de230dd1d61a56b` | `Qwen3-0.6B-Q4_K_M.gguf`, 396705472 bytes, `ac2d97712095a558e31573f62f466a3f9d93990898b0ec79d7c974c1780d524a` |
| Qwen3.5-0.8B | `2fc06364715b967f1860aea9cf38778875588b17`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen3.5-0.8B) | Unsloth `6ab461498e2023f6e3c1baea90a8f0fe38ab64d0` | `Qwen3.5-0.8B-Q4_K_M.gguf`, 532517120 bytes, `bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517` |
| Gemma 3 1B IT | `dcc83ea841ab6100d6b47a070329e1ba4cf78752`; Gemma Terms of Use; [card](https://huggingface.co/google/gemma-3-1b-it) and [terms](https://gemma.ai/resources/terms/) | Bartowski `116f76234503685a98f572982177b11d44ec8ff1` | `google_gemma-3-1b-it-Q4_K_M.gguf`, 806058496 bytes, `12bf0fff8815d5f73a3c9b586bd8fee8e7b248c935de70dec367679873d0f29d` |
| Qwen2.5-1.5B-Instruct | `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) | Bartowski `9eadc66189c7641e1ddd226b8267a9119b2ce2d4` | `Qwen2.5-1.5B-Instruct-Q4_K_M.gguf`, 986048768 bytes, `1adf0b11065d8ad2e8123ea110d1ec956dab4ab038eab665614adba04b6c3370` |
| Qwen3-1.7B | `70d244cc86ccca08cf5af4e1e306ecf908b1ad5e`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen3-1.7B) | Unsloth `d7f544eead698dbd1f15126ef60b45a1e1933222` | `Qwen3-1.7B-Q4_K_M.gguf`, 1107409472 bytes, `b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897` |
| Qwen3.5-2B | `15852e8c16360a2fea060d615a32b45270f8a8fc`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen3.5-2B) | Unsloth `f6d5376be1edb4d416d56da11e5397a961aca8ae` | `Qwen3.5-2B-Q4_K_M.gguf`, 1280835840 bytes, `aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223` |
| Qwen3-4B-Instruct-2507 | `cdbee75f17c01a7cc42f958dc650907174af0554`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) | Unsloth `a06e946bb6b655725eafa393f4a9745d460374c9` | `Qwen3-4B-Instruct-2507-Q4_K_M.gguf`, 2497281120 bytes, `3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597` |
| Qwen3.5-4B | `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`; Apache-2.0; [card](https://huggingface.co/Qwen/Qwen3.5-4B) | Unsloth `e87f176479d0855a907a41277aca2f8ee7a09523` | `Qwen3.5-4B-Q4_K_M.gguf`, 2740937888 bytes, `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` |

Vision candidates require separately verified F16 projectors:

| Candidate | File, bytes, LFS SHA-256 |
|---|---|
| Qwen3.5-0.8B | `mmproj-F16.gguf`, 204987232 bytes, `56e4c6cfe73b0c82e3e82bc518d7591997e61d81f723fc41a586f4fa69ea2453` |
| Qwen3.5-2B | `mmproj-F16.gguf`, 668227264 bytes, `7035e9cb8d7c6a9681d07eef9a364783e86ea4cd73faab2eabb4f43a101830c7` |
| Qwen3.5-4B | `mmproj-F16.gguf`, 672423616 bytes, `cd88edcf8d031894960bb0c9c5b9b7e1fea6ebee02b9f7ce925a00d12891f864` |

## Guardrails and next use

- Revalidate current revisions, license and hashes immediately before any authorized acquisition. Compare the downloaded file SHA-256 to the recorded LFS value; metadata alone is not file verification.
- Gemma terms acceptance is required. Third-party quantization metadata is not publisher endorsement or proof of model rights.
- Qwen3.5 architecture and projector pairing are published claims, not tested compatibility with the pinned runtime. Context cards do not establish memory fit.
- No benchmark result, language score, vision result or candidate ranking is established here.
- M0-04 remains blocked until its measured RAM gate is met. Its later run must use the dedicated ignored runtime path and commands in the local M0-02 research handoff; never fetch or check out llama.cpp in the MIKASA worktree.
