# MIKASA engineering kit

This is a reference and validation kit. It contains no live personal assistant, model weights, credentials, provider requests, installers or deployment scripts. Open MIKASA.md in a Markdown reader with the five adjacent SVG diagrams. The standalone HTML edition contains the same engineering reference with embedded diagrams.

## 1 · Verify the test kit

Use CPython 3.11 or 3.12 from the extracted folder. The runner and tests use only the standard library. Windows users may substitute py -3 for python. The five tests use an in-memory database and a synthetic loopback stream.

~~~sh
python -B -m unittest discover -s tests -v
~~~

## 2 · Inventory Windows

Read bench/probe.ps1 in a text editor. From PowerShell in this folder run the following if permitted by your local script policy.

~~~powershell
.\bench\probe.ps1
~~~

It prints a limited local inventory. It does not change settings, install drivers or upload data. Tool detection checks the executable search path only. An absent nvidia-smi does not prove an absent GPU. On Linux ARM, collect uname -m, lscpu, free -h and df -h locally instead. Do not publish personal host names, addresses, account IDs or credentials.

## 3 · Benchmark a local model

Use a verified llama.cpp build supporting the chosen architecture and chat template. Obtain the chosen GGUF directly from a reviewed model publisher and check its revision, license and checksum. The examples assume the selected local file is named model.gguf and the binaries are on PATH. Record the exact file identity in results-template.csv. Test without the projector first. Use --help to check the pinned release's accepted flags. These are separate tests. Stop the server before running the standalone throughput test to avoid double allocation.

~~~sh
llama-bench -m model.gguf -p 128,512,2048 -n 64 -t 4 -ngl 0 -r 5
llama-server -m model.gguf -a mikasa --host 127.0.0.1 --port 8080 -c 2048 -np 1 -t 4 -ngl 0 --reasoning off
~~~

On Windows an executable in the current directory needs a .\ prefix. On an A1 use -t 2 and -ngl 0. For a CUDA comparison increase -ngl in steps such as 8 and 16, stopping if memory is tight. Keep -np 1 for a single inference slot even when testing multiple clients. This measures queue effects. Check the server log to confirm actual GPU offload. Use a fresh process to measure cold startup and separately time launch to healthy state. Avoid untrusted local clients while testing a loopback server. Never expose port 8080 publicly.

With the server running, use a second terminal on the same host. No remote URL or API key is accepted. The script uses only the endpoint on 127.0.0.1. Keep filenames unique. Existing results are not overwritten.

~~~sh
python bench/run.py --rounds 3 --clients 1 --out smoke.json
python bench/run.py --rounds 30 --clients 1 --out one.json
python bench/run.py --rounds 30 --clients 4 --out four.json
~~~

The first request in each run is reported separately. It is cold only when the runtime really was restarted. Tests include simple language classification, mixed speech transcribed as text and examples of ambiguity, disallowed payments and untrusted instructions. No real action takes place. Each round repeats 12 examples with temperature zero and max_tokens 64. This compares raw JSON output without grammar constraints. Measure grammar-constrained generation and actual tool success in separate integration tests. Do not tune production prompts on this set and claim generalization.

- ttft_ms measures request start to the first non-whitespace content delta. It ignores role-only and separate reasoning fields. Keep reasoning off. It cannot distinguish inline reasoning text.
- finish_ms includes receipt of the stream end marker. Failed responses count separately. Percentiles are nearest rank on cleanly completed streams, including malformed model answers. The valid and correct fields are counts out of n.
- A missing streaming terminator is a failure. If the first call fails, inspect local server logs and choose a fresh output filename after fixing the connection.
- Check server logs for token throughput. Use the runtime tokenizer. Measure wall power independently. Fill results-template.csv per model, device, build and concurrency. The blank sheet contains no inferred measurements.
- A model returning the label block never substitutes for the deterministic policy engine. Execute no model-generated output from this test.

## 4 · Contract fixtures

contracts/openapi.yaml is an initial internal API surface. It assumes a trusted local backend, mutual TLS and a user session. contracts/event.schema.json is a versioned minimal event. Enforce UUID format checking explicitly. contracts/schema.sql is a logical prototype, not an encrypted database implementation. Use a fresh test database only. Validate rights on both writes and reads. See the reference for additional policy, state-machine and migration requirements.

## 5 · Production gate

The test suite proves only selected invariants, streaming parsing and percentile logic. It is not hardware benchmarking or a security audit. No cloud account access, device command, actual message delivery or billing action is included.
