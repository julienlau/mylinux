# Bench notebook: llama.cpp and Strata on gaia (Qwen4-35B-A3B, RTX 5070 Laptop 8 GB)

One entry per step, newest last. Each entry: what was done, the command or file, the outcome, and the figures that go
with it, so the article can be written from this file. Raw results: `data/<run>/trials.jsonl` (copied from `gaia:~/src/llm-tuning/runs/`).
Scripts: `scripts/` (copies of what ran on gaia). Figures: `figures/`.

Purpose (decided 2026-12-08): a blog article, not daily-use tuning. Both tools at 32k
context with the same model file; tuning for real use at 256k is a later, separate study. Target: 50 tok/s decode.

## Hardware and software

| Item | Value |
|---|---|
| Host | gaia: ASUS ROG Strix G16 (G615LP) laptop; Intel Core Ultra 9 275HX (8 P-cores + 16 E-cores, 24 threads), 96 GB RAM installed (91 GiB visible to Linux), NVMe |
| GPU | NVIDIA GeForce RTX 5070 Laptop, 8 GB (7,619 MiB free at start), sm_120, driver with CUDA 13.5 |
| llama.cpp | commit 307ffd874 (build 13084), built 2026-12-07 with CUDA 13.5, `-DCMAKE_CUDA_ARCHITECTURES=120` |
| Strata | 0.2.29 (engine 0.1.73, Control 0.1.77) after `strata update` on 2026-12-08; Qwen4 engine `strata-q4-lite` 0.1.77 |
| Model files | `SC117/Qwen4-35B-A3B-abliterated-UD-GGUF`, UD-IQ2_XS, revision `adc42b50ad` (2026-12-07 17:53 UTC). **Includes the official Qwen4 MTP update of 2026-12-07**: Qwen pushed new MTP weights (`Qwen/Qwen4-35B-A3B` commit `e45bb9529f`, 2026-12-07 12:22 UTC), Unsloth announced it the same day ([r/unsloth, 2026-12-07 14:17 UTC](https://www.reddit.com/r/unsloth/comments/1yf4ajl/qwen4_mtp_official_update_1520_faster/): MTP lives in shard 1; draft acceptance and speed up 15 to 20% with MTP drafting), and SC117 re-synced UD-IQ2_XS at 17:32 UTC (commit `baf349ada5`: part 1 changed `6a87c51d…` to `e26fdebd…`, part 2 unchanged). Downloads (Europe/Paris): part 2 on 2026-12-07 23:39, part 1 on 2026-12-08 09:43; part 1 SHA-256 checked at 09:57 = `e26fdebdf2c17325…`, the post-update file. Strata pack `SC117/Qwen4-35B-A3B-abliterated-Strata` downloaded 2026-12-08 09:25 to 09:56; its MTP sidecar `Qwen4-35B-A3B-MTP.strata` came at 09:25, two minutes before SC117 added the updated sidecar `…-MTP-ptq-e45bb9529f2e.strata` (08:27 UTC), so the local one is the legacy MTP. Qwen pushed a second MTP update (`c93e56b887`, 2026-12-08 06:25 UTC) that SC117 had not synced at 16:30. **MTP is not used anywhere in this study** (llama-server skips the `blk.40.nextn.*` tensors; Strata installed with `--mtp off`), so neither the update nor the legacy Strata sidecar affects these numbers. MTP drafting is a part 2 candidate. |
| Load generator | NVIDIA AIPerf 0.14.0 (with the `botorch` extra: BoTorch 0.18.1, GPyTorch 1.15.2, Optuna 5.1, PyTorch 2.15 CPU) |
| Profilers | Nsight Systems 2026.6.1, Nsight Compute 2026.4.1 |
| Monitoring | Prometheus (localhost:9090, 15 s scrape) with `nvidia_gpu_exporter` (gaia:9835) and node exporter (gaia:9100); Grafana dashboard "NVIDIA GPU Metrics" |

## Steps

### 2026-12-07 evening: tools

- Upgraded llama.cpp from 4413a19 to 307ffd874 (old build kept in `build-4413a19`). `llama-server.service` untouched.
- Installed AIPerf in `~/src/llm-tuning/.venv`. Nsight Systems and Compute were already installed.
- `kernel.perf_event_paranoid` lowered from 4 (Ubuntu 26.04 default) to 2 until reboot, so Nsight Systems can sample
  CPU call stacks of the profiled process. Nsight Compute still needs sudo (`RmProfilingAdminOnly=1`).
- Wrote `scripts/tune.py`: starts llama-server with given flags, waits for health, runs one AIPerf workload, stops it;
  `run`, `baseline`, `search --sampler botorch|random`. AIPerf takes token counts from the server
  (`--use-server-token-count`), `ignore_eos` forces the output length, thinking off.

### 2026-12-07 23:40: first smoke test (UD-IQ4_XS, 256k context)

All paths work (manual flags, automatic fit, Nsight capture). 26.4 tok/s with every expert on the CPU. Run `smoke`.

### 2026-12-08 07:23: switch to UD-Q2_K_XL, VRAM budget at 256k

Part 2 of every SC117 GGUF tier is the same 11.5 GB file (one table, `per_layer_token_embd`), hard-linked instead of
downloaded again. At 256k the GPU holds 2.0 GB of dense weights, 2.7 GB of KV (q8_0), 0.7 GB of indexer cache and
1.1 GB of compute buffer: only 2–6 expert layers fit. The automatic fit was half as fast because it keeps an f16 KV
cache, moves 20 dense layers to the CPU and uses 4 threads. Runs `smoke-q2`.

### 2026-12-08 07:39: context 16k, then 32k

At 16k the expert offload pays (22.7 → 31.2 tok/s from 0 to 15 expert layers on the GPU); one step further loads and
then crashes with CUDA out-of-memory on the first request. 32k chosen as the study context. Runs `smoke-q2-16k`,
`smoke-q2-32k`.

### 2026-12-08 08:12: baseline (automatic fit), predictions written first

4k in / 256 out: 22.1–23.9 output tok/s, TTFT 4.8 s, decode
34–37 tok/s. 28k in: 7.6–8.0 tok/s, TTFT 33 s (prediction was too pessimistic). Runs `phase1-4k`, `phase1-28k`.

Figures: `figures/telemetry-phase1-4k.png`, `telemetry-phase1-28k.png`, `grafana-gpu-phase1-*.png`, `grafana-node-phase1-*.png`.

### 2026-12-08 08:28: BoTorch search, 25 trials (Q2_K_XL, 32k, 4k workload)

Best 27.4 tok/s (+20%), all of it from prompt processing (`-ub 2048` halves TTFT). Decode did not move. Same settings
measured twice gave 27.4 and 21.7: one run per trial is too noisy. 18–24 generation threads collapse decode. Run
`search-botorch-4k`.

Figures: `figures/search-progress.png`, `search-prompt-vs-decode.png`, `search-noise.png`, `telemetry-search-botorch-4k.png`, `grafana-*-search-botorch-4k.png`.

### 2026-12-08 09:25: Strata update, model choice for the comparison

- `strata update --yes`: 0.2.24 → 0.2.29, test-started, rollback kept.
- Strata's fit rule for gaia: Compact build, PLE Q8. Downloaded SC117's abliterated Compact `.strata`, PLE Q8_0, MTP,
  Loop and tokenizer to `~/src/strata-data/models/qwen4-35b-a3b-abliterated/` (SHA-256 check at the end of the
  download script).
- Decided: the **same UD-IQ2_XS GGUF in both tools** (more room on the 8 GB card; closest to Compact). Part 1 checked
  against its SHA-256. Strata takes it as a custom build "run as UD-IQ3_XXS" (`--gguf-file shard1=… shard2=…`) and
  re-lays it into its own prepared files.

### 2026-12-08 09:50: Strata set up on the same UD-IQ2_XS file

- Downloads finished 09:56 and every file matches SC117's `SHA256SUMS.txt` (Compact `.strata`, PLE Q8_0, MTP, Loop,
  tokenizer). The IQ2_XS GGUF part 1 matches its Hugging Face SHA-256.
- First Strata setup on IQ4_XS stopped on the file name (Strata expects Unsloth's official names); abandoned when we
  switched to IQ2_XS.
- Command (log `gaia:~/src/llm-tuning/runs/strata-setup-iq2.log`):
  `strata install --family qwen4-35b-a3b --model UD-IQ3_XXS --gguf-dir ~/src/strata-data/models/sc117-ud-iq2_xs
  --gguf-file shard1=… --gguf-file shard2=… --custom-label sc117-abliterated-UD-IQ2_XS --context 32768 --kv int8
  --mtp off --loop off --vision no --effort off --yes --no-start`
- It downloaded the Qwen4 engine `strata-q4-lite` 0.1.77 (718 MB) and wrote 12 GB of prepared files (a 40-layer trunk
  view and an expert profile) under `prepared/UD-IQ3_XXS/`. It warned that sm_120 has "not run with this model yet".
- Run config `~/src/strata/strata-qwen4-35b-a3b-custom-sc117-abliterated-ud-iq2-xs.json`, start script
  `run-qwen4-35b-a3b-custom-sc117-abliterated-ud-iq2-xs.sh`, port 8080. Engine arguments Strata chose:
  `--expert-cache auto --prefill 4096 --vram-reserve-mib 512 --kv int8 --spec 2 --max-context 32768`, PLE read from
  the same GGUF part 2 as llama.cpp. Thinking, drafting, Loop off.
- Strata's own tuning knobs to look at: `--expert-cache`, `--prefill`, `--vram-reserve-mib`, `--kv`, `--spec`, and
  its built-in `strata tune` (bounded configuration search): a natural comparison with the BoTorch loop.

### 2026-12-08 10:25: llama.cpp memory edge with UD-IQ2_XS at 32k

Same probe as for Q2_K_XL: q8_0 KV, 8 threads, `-ub 2048`, 512 in / 64 out, 3 requests, `ignore_eos`. Run
`smoke-iq2-32k`.

| Setting | VRAM after load | Output tok/s | TTFT p50 | Decode (1/ITL p50) |
|---|---|---|---|---|
| automatic fit (`--fit on`) | 6,727 MiB | 32.1 | 611 ms | 42 tok/s |
| all experts on CPU (`--n-cpu-moe 40`) | 3,219 MiB | 28.3 | 821 ms | 39 tok/s |
| `--n-cpu-moe 30` | 5,839 MiB | 29.0 | 705 ms | 37 tok/s |
| `--n-cpu-moe 27` | 6,625 MiB | 29.9 | 657 ms | 36 tok/s |
| `--n-cpu-moe 25` | 7,149 MiB | 32.9 | 607 ms | 45 tok/s |
| `--n-cpu-moe 23` | 7,641 MiB | loads, then CUDA out of memory on the first request | | |

IQ2_XS leaves room for 15 expert layers on the GPU at 32k (Q2_K_XL: same 15 at 16k). With 3 requests of 64 tokens
the decode column is noisy and not monotonic; it only says that whole-layer offload moves decode by a few tok/s.

### 2026-12-08 10:30: Strata backend in the bench script, parity smoke

- `tune.py --backend strata` writes a copy of Strata's run config into the trial folder (engine flags under test
  replaced in its `args`) and starts `strata serve --profile <copy> --host 127.0.0.1 --port 8790 --offline`.
  Baseline = the run config as `strata install` wrote it, the counterpart of llama.cpp's `--fit on`.
- Strata's chat API has no `ignore_eos`, so comparisons now use the same rule on both tools: `temperature: 0`, the
  model stops at end of sequence or at `--osl`, and the actual output length is reported (`--eos natural`, the
  default). `--eos ignore` keeps the old forced length for llama.cpp-only runs.
- Strata answers `/health` with 200 only once the model is loaded (`"loaded": true`), so the harness wait works
  unchanged. Load: 12–25 s (experts read into RAM at 6 GB/s, then 3,806 of the 10,240 experts, 3.52 GiB, copied into
  the GPU expert cache).
- Parity smoke, 512 in / 64 out, 3 requests, natural stop (run `smoke-parity-iq2-32k`):

| Tool, own configuration | VRAM after load | Input tokens | Output tokens | Output tok/s | TTFT p50 | Decode (1/ITL p50) |
|---|---|---|---|---|---|---|
| Strata (run config from `strata install`) | 7,129 MiB | 537 | 64 | 73.3 | 338 ms | 103 tok/s |
| llama.cpp (`--fit on`) | 6,727 MiB | 537 | 64 | 32.2 | 610 ms | 42 tok/s |

Same token counts on both sides, so the workload is identical. Strata's decode is 2.5× llama.cpp's on the same file.
The difference in method: llama.cpp places whole layers (all 256 experts of a layer on the GPU or none), Strata
caches the most-used individual experts on the GPU (86% of routed experts hit the cache on the first request, 1.4%
crossed PCIe). Strata's timings also show `draft_n: 16, draft_n_accepted: 0` with drafting off in the run config:
to check, it gave nothing here.

### 2026-12-08 10:33: predictions for the two-tool baselines (written before running)

Workloads as in phase 1: 4k in / 256 out (8 requests, 2 warmup) and 28k in / 256 out (4 requests, 1 warmup),
3 server restarts each, concurrency 1, natural stop.

| | Decode | TTFT p50 | Output tok/s |
|---|---|---|---|
| Strata, 4k | 90–100 tok/s | 2.5–3 s | 40–50 |
| llama.cpp fit, 4k | 38–44 tok/s | 3.5–4.5 s | 23–27 |
| Strata, 28k | 75–90 tok/s | 15–25 s | 9–13 |
| llama.cpp fit, 28k | 33–40 tok/s | 25–33 s | 6.5–8.5 |

Reasoning: decode from the smoke, a little slower with a longer KV. TTFT scales with the prompt (Strata prefilled
537 tokens in 0.34 s; llama.cpp's Q2 baseline took 4.8 s for 4k). Risk: at 4k, 50 tok/s *output* throughput needs
TTFT under about 2.4 s, so the target is met on decode for Strata but probably not on end-to-end throughput.

### 2026-12-08 10:50: Strata's `draft_n` with drafting off

The smoke reply carried `"draft_n": 16, "draft_n_accepted": 0` although the run config says `"drafting": "off"`.
From Strata Control's source (`strata_control/drafting.py`, `strata_cli/launch/adopt.py`, `qwen4_family.py`):

- `"drafting": "off"` only removes the *model* drafters (MTP draft layer, DFlash2). The engine also has a **suffix
  drafter** (`suffix_drafter.cpp` in `strata-q4-lite`): it proposes tokens by matching the recent output against text
  already in the context, like llama.cpp's n-gram lookup. It stays on unless the engine gets `--suffix-draft 0`.
- `--spec 2` is mandatory for a native pack ("the engine refuses a native pack without a spec window, T >= 2"): a
  2-token verify window. With `--suffix-draft 0` that is plain decode, one token per step.
- Control writes `--suffix-draft 0` only for some Intel Arc installs, where its own notes say speculation with an
  IQ2_XS pack was not bit-equal to plain decode ("near-tie flips from token 56 to 185 with spec 2"). Our CUDA install
  did not get it, so **Strata's baseline runs with the suffix drafter on**; llama.cpp's baseline has no drafting.
- On AIPerf's synthetic prompts (random token text) the drafter should rarely match, so its effect on this benchmark
  should be small; on real use (code edits, quoting) it could matter. To measure, not assume.

Queued after the baselines (`gaia:~/src/llm-tuning/strata_draft_check.py`, run `strata-suffix-draft`): the same
three prompts (counting, a code rewrite, prose) on Strata with the drafter on and off, temperature 0, recording
`draft_n`, accepted drafts, decode speed and a hash of the text (is the output identical?); then the 4k workload with
`--suffix-draft 0`, 3 restarts (run `strata-nodraft-iq2-4k`), to put a parity number next to the baseline.
`tune.py` takes `--suffix-draft` for Strata.

### 2026-12-08 11:00: prompt processing over PCIe in llama.cpp: mechanism, test, predictions

The telemetry hypothesis (9 GB/s host→GPU during prefill, CPU nearly idle) matches what the code does:

- `ggml_backend_cuda_device_offload_op` (`ggml/src/ggml-cuda/ggml-cuda.cu`) returns true for any op whose batch is
  at least `GGML_OP_OFFLOAD_MIN_BATCH` tokens (default 32). The scheduler then runs that op on the GPU even when its
  weights sit in host memory, copying the weights over first. Decode (1 token) stays on the CPU. `--no-op-offload`
  turns this off.
- What crosses the bus: the whole expert tensors of every CPU-held layer, all 256 experts, once per physical batch
  (`-ub`). In the UD-IQ2_XS file, expert weights are 10.18 GB for the 40 layers; with `--n-cpu-moe 25`, 6.06 GB sit in
  host memory.
- A 4,096-token prompt is about 4,122 tokens after the chat template. With `-ub 512`: 8 full batches plus a
  26-token remainder (under 32, so it runs on the CPU), so 8 × 6.06 = 48.5 GB copied. With `-ub 2048`: 2 full
  batches, 12.1 GB. At the observed ~9 GB/s that is about 5.4 s against 1.3 s of copying: the halved TTFT.
- The link is PCIe 5.0 x16 (`nvidia-smi`: gen 5 max and current, width 16), good for ~50 GB/s in practice, so 9 GB/s
  is far below the bus. Likely reason: with `mmap` the expert weights are ordinary pageable memory, and CUDA copies
  pageable memory through a staging buffer. llama-server itself warns "tensor overrides to CPU are used with mmap
  enabled - consider using --load-mode none for better performance": without mmap the host weights can go to pinned
  (page-locked) memory, which the GPU reads by DMA directly.

Test (`gaia:~/src/llm-tuning/after-baselines.sh`, runs `pcie-iq2-4k` and `pcie-iq2-4k-nsys`): UD-IQ2_XS, 32k,
`--n-cpu-moe 25`, q8_0 KV, 8 threads, 4k in / 64 out, 3 requests; first without the profiler, then the three main
arms under Nsight Systems (CUDA API and memcpy trace, OS runtime, CPU sampling) to count the bytes and time of every
host→device copy during prefill and decode.

| Arm | Prediction: TTFT | Prediction: host→GPU during one prefill |
|---|---|---|
| `-ub 512`, mmap | 5–7 s | ~48 GB at ~9 GB/s |
| `-ub 2048`, mmap | 1.5–2.5 s | ~12 GB at ~9 GB/s |
| `-ub 512`, `--no-op-offload` | 15–30 s (experts computed by 8 CPU threads) | ~0 |
| `-ub 512`, pinned (`--load-mode none`) | 2.5–4 s | ~48 GB at 20–25 GB/s |
| `-ub 2048`, pinned | 1–1.5 s | ~12 GB at 20–25 GB/s |

Decode should be the same in every arm (batch of 1, never offloaded). If the pinned arms are not faster, the
bandwidth limit is elsewhere (the copy engine, or llama.cpp copying tensor by tensor with sync points), and the trace
will show which.

### 2026-12-08 11:00: two-tool baselines (results)

Runs `base-{strata,llama}-iq2-{4k,28k}`, 10:32–10:52. Numbers below are **cache misses only** (see the next entry):
median over 3 server restarts, 6 requests per restart at 4k and 3 at 28k.

| | Decode, predicted | Decode | TTFT, predicted | TTFT | Output tok/s, predicted | Output tok/s |
|---|---|---|---|---|---|---|
| Strata, 4k | 90–100 | 94–103 | 2.5–3 s | 1.35–1.38 s | 40–50 | 62–63 |
| llama.cpp fit, 4k | 38–44 | 33–39 | 3.5–4.5 s | 3.79–3.88 s | 23–27 | 20.5–22.5 |
| Strata, 28k | 75–90 | 88–90 | 15–25 s | 8.4–8.5 s | 9–13 | 18.5–21 |
| llama.cpp fit, 28k | 33–40 | 42 | 25–33 s | 26.8–26.9 s | 6.5–8.5 | 7.0 |

- Strata meets the 50 tok/s target at 4k on both decode and end-to-end throughput; llama.cpp's automatic fit meets
  neither. Decode: Strata 2.5× (4k) and 2.1× (28k). Prompt processing: Strata 3,000 (4k) and 3,400 (28k) tokens/s,
  llama.cpp 1,070–1,080, a factor of 2.8–3.2.
- My predictions for Strata's prompt processing were far too pessimistic (I scaled from a 537-token prompt, which is
  dominated by fixed costs). llama.cpp's were right.
- Output lengths differ (natural stop, temperature 0): llama.cpp 210–223 tokens, Strata 198–256. Same prompts, so
  the two tools do not produce the same text; decode tok/s is the comparable metric, end-to-end throughput is
  slightly favoured by longer outputs.
- Power and heat (Prometheus): no throttling worth mentioning (0–0.2 s of power-cap or thermal slowdown per run).
  Strata pulls up to 114–116 W (the limit is 115 W) and reaches 84–87 °C; llama.cpp stays under 78 W and 83 °C.

Figures: `figures/tools-baseline.png`, `telemetry-base-*.png`, `grafana-{gpu,node}-base-*.png`.

### 2026-12-08 11:05: correction, AIPerf reused the warmup prompts (prompt-cache hits)

In every run so far, the last *warmup-count* measured requests (2 of 8 at 4k, 1 of 4 at 28k) came back in
0.1–0.4 s. AIPerf generated only as many prompts as `--request-count` and wrapped around after the warmup, so those
requests repeated a warmup prompt and the server answered from its prompt cache (`usage_prompt_cache_read_tokens`
equals the prompt length in the per-request records). Both tools have a prompt cache, so both were affected.

- Effect: medians (TTFT, ITL) barely move; AIPerf's `output_token_throughput_avg` is inflated by 3–6 tok/s (llama.cpp
  4k: 24.5 reported vs 21.6 clean; Strata 4k: 66.1 vs 62.6). This also applies to phase 1 and to the BoTorch search
  (8 requests, 2 warmup: 2 hits per trial), whose ranking it can bias towards slow-prefill settings.
- Fix: `tune.py` now passes `--num-conversations <requests + warmup>` (checked: 6 requests, 6 distinct prompts, no
  hits). Earlier runs are re-scored from the per-request records copied to `data/<run>/requests-<tag>.jsonl`;
  `make_figures.py` has `clean(run, tag)`, which drops requests whose prompt was read from the cache.

### 2026-12-08 11:05: Strata's suffix drafter (results)

`strata_draft_check.py`, temperature 0, 400 tokens max, two runs per prompt (`data/strata-suffix-draft/`):

| Prompt | Drafter on: decode | drafted / accepted | Drafter off: decode | Same text on and off? |
|---|---|---|---|---|
| count to 120 | 102–107 tok/s | 16 / 0, then 0 / 0 | 99–101 tok/s | yes |
| rewrite code with type hints | **144–145 tok/s** | 201 / 152, 235 / 158 | 84–88 tok/s | yes |
| 200 words of prose | 79–89 tok/s | 9 / 2, 2 / 1 | 83–90 tok/s | no, but it also differs between two runs with the drafter off |

- The drafter is a free +65% when the answer copies the prompt (code edits) and neutral elsewhere. On these prompts
  it did not change the text; the prose answer varies from run to run even with the drafter off, so Strata at
  temperature 0 is not bit-reproducible run to run (not checked yet for llama.cpp).
- On the AIPerf workload, drafter off (`strata-nodraft-iq2-4k`): decode 85–87 tok/s, TTFT 1.41–1.43 s, output
  58–58.5 tok/s, against 94–103 / 1.35–1.38 / 62–63 with the drafter on. **For the like-for-like comparison with
  llama.cpp (no drafting) use the drafter-off numbers**: Strata is still 2.3× llama.cpp's decode at 4k.

### 2026-12-08 11:10: PCIe hypothesis, tested with Nsight Systems (results)

Runs `pcie-iq2-4k` (no profiler) and `pcie-iq2-4k-nsys` (Nsight Systems; per-request breakdown by
`scripts/nsys_phases.py`, output `data/pcie-iq2-4k-nsys/phases.jsonl`). UD-IQ2_XS, `--n-cpu-moe 25`, q8_0 KV,
8 threads, 4,122-token prompts, cache misses only.

| Arm | TTFT predicted | TTFT | Host→GPU per prefill | Copy-engine time | GPU kernels | GPU idle | Host time in `cudaMemcpyAsync` |
|---|---|---|---|---|---|---|---|
| `-ub 512`, mmap | 5–7 s | 3.78 s | 24 GB, pageable | 0.95 s (25 GB/s) | 1.52 s | 1.26 s | 1.89 s |
| `-ub 2048`, mmap | 1.5–2.5 s | 2.23 s | 8 GB, pageable | 0.35 s (23 GB/s) | 1.31 s | 0.56 s | 0.63 s |
| `-ub 512`, pinned (`--load-mode none`) | 2.5–4 s | 2.70 s | 24 GB, pinned | 0.90 s (27 GB/s) | 1.51 s | 0.40 s | 0.07 s |
| `-ub 2048`, pinned | 1–1.5 s | 1.89 s | (not traced) | | | | |
| `-ub 512`, `--no-op-offload` | 15–30 s | 20.9 s | ~0 | | | | |

What holds and what does not:

1. **Holds: prompt processing ships CPU-held expert weights to the GPU.** 24 GB per 4k prompt at `-ub 512`. Turning
   it off (`--no-op-offload`) makes the CPU do the experts and prefill 5.5× slower, so the copies are worth it.
2. **Wrong: "only 9 GB/s" and "bound by PCIe".** While copying, the bus runs at 23–27 GB/s; the 9 GB/s came from
   nvidia-smi's coarse samples. Copies take 0.95 s of a 3.78 s prefill (25%); kernels take 1.5 s.
3. **Wrong: "all 256 experts per batch".** This llama.cpp build has a copy callback that ships only the experts
   the batch routes to (`llama-context.h`: "copies only the experts used by MUL_MAT_ID"): 24 GB instead of the 48 GB
   I predicted. A 512-token batch touches about half of the experts of a layer, a 2,048-token batch about two thirds.
4. **New: the biggest loss is host-side staging.** With mmap the weights are pageable memory; each `cudaMemcpyAsync`
   first copies them on the CPU into a pinned staging buffer, and the GPU sits idle meanwhile (1.26 s). Pinned host
   memory (`--load-mode none`) removes it: −1.1 s of TTFT (−29%) for the same 24 GB. This is what llama-server's
   startup warning ("consider using --load-mode none") is about.
5. **Why `-ub 2048` halved TTFT, corrected:** bigger batches share experts, so 3× fewer bytes (24 → 8 GB), hence less
   copy-engine time *and* less staging. Fewer, larger kernels also save 0.2 s.
6. **Copies and kernels do not overlap** (GPU busy ≈ kernels + copies in every arm). Overlapping them would hide up to
   0.9 s more; that is the next lever after pinning.
7. **Decode, as hypothesised, is not about PCIe**: 0.11 GB of activations per 64 tokens, no weights. Per token
   (23.6 ms with this config) the GPU is busy 10.6 ms and waits 13 ms for the CPU to compute the experts of the 25
   host layers. That is the gap to Strata, which keeps the most-used experts of *every* layer on the GPU instead.

Figure: `figures/pcie-breakdown.png` (stacked bars: kernels, copies, idle per prefill; decode split per token).

Found on the way: **llama.cpp has a GPU cache for CPU-held experts**, `--moe-cache-mib N` (default 0, off), plus
`--moe-cache-cpu-share F` (share of cache misses the CPU computes instead of uploading). It is the same idea as
Strata's expert cache, it is off in the baseline, and the BoTorch search never saw it. The fair "tuned llama.cpp"
arm has to include it.

### 2026-12-08 11:40: llama.cpp MoE cache, mechanism, probe, predictions

How it works (`src/llama-moe-cache.{h,cpp}`): a VRAM cache of individual experts of the layers whose experts sit in
host memory (whole layers only, so it pairs with `--n-cpu-moe`). Eviction is LRU within frequency classes (decayed use
count, "CRF"). Only ubatches of at most 32 tokens (decode) put experts in the cache; a miss is uploaded over PCIe and
then read from VRAM (or, with `--moe-cache-cpu-share F`, a share F of the misses is computed on the CPU instead).
Prompt batches only *read* the cache, so a prompt does not evict the experts that generation uses; for them the
op-offload copies of the previous entry take the experts that are cached from VRAM instead of over PCIe. The server
logs the hit rate at shutdown (needs `-lv 4`). One expert of this file is about 1 MB (256 experts per layer).

Probe, seen **before** these predictions (one run, `runs/probe-moecache`, 4k in / 64 out, 2 requests):
`--n-cpu-moe 40` (all experts on the host, which frees VRAM for the cache), `--moe-cache-mib 3800` (39% of the
9.7 GB of host experts), `-ub 2048`, pinned: decode hit rate **92%**, ITL p50 13.4 ms (~75 tok/s), TTFT 1.94 s, VRAM
7.3 GB of 8 GB after the run. So the cache roughly doubles llama.cpp's decode speed.

Full runs, written before launching (`runs/moecache-iq2-4k`, `runs/moecache-iq2-28k`; same workloads as the
baselines: 4,096 in / 256 out with 8 requests + 2 warmup, and 28,672 in / 256 out with 4 + 1; unique prompts;
every arm `-ub 2048`, pinned, q8_0 KV, 8 threads; 3 repeats, arms interleaved inside each repeat):

| Arm | Decode tok/s | TTFT | Output tok/s | Why |
|---|---|---|---|---|
| 4k, `-ncmoe 25`, no cache ("tuned, no cache") | 40–45 | 1.8–2.0 s | 28–33 | the PCIe-test config with 256 tokens out |
| 4k, `-ncmoe 40`, cache 3,800 MiB | 70–78 | 1.9–2.1 s | 44–50 | the probe; longer outputs keep the hit rate |
| 4k, `-ncmoe 40`, cache 2,000 MiB | 55–68 | 1.9–2.1 s | 38–46 | 20% of the experts cached, hit rate ~75–85%, more uploads per token |
| 4k, `-ncmoe 32`, cache 1,900 MiB | 60–70 | 1.8–2.0 s | 40–47 | 8 whole layers on the GPU + 24% of the other experts cached |
| 4k, `-ncmoe 40`, cache 3,800, CPU share 0.25 | probe ±3 | same | same | at 92% hits there are few misses to move to the CPU |
| 28k, `-ncmoe 25`, no cache | 35–42 | 13–16 s | 10–12 | longer attention; baseline (`-ub 512`, mmap) was 42 / 26.9 s / 7.0 |
| 28k, `-ncmoe 40`, cache 3,800 MiB | 60–70 | 13–16 s | 13–15 | |

Expectation against Strata (drafter off: decode 85–87, TTFT 1.41–1.43 s at 4k): the cache closes most of the decode
gap but not all of it; Strata's TTFT stays ahead.

### 2026-12-08 13:20–13:58: llama.cpp MoE cache (results)

Runs `moecache-iq2-4k` and `moecache-iq2-28k`: 23 runs, all loaded and finished. Ranges are min–max over the 3
restarts, cache misses only (8 requests per restart at 4k, 4 at 28k; with unique prompts nothing was filtered).
Cache hit rates come from the server log at shutdown (`data/<run>/moecache-stats.txt`).

| Arm | Decode, predicted | Decode | TTFT, predicted | TTFT | Output tok/s, predicted | Output tok/s | Decode hit rate | VRAM after |
|---|---|---|---|---|---|---|---|---|
| 4k, `--fit on` (baseline, `-ub 512`, mmap) | | 33–39 | | 3.79–3.88 s | | 20.5–22.5 | no cache | 6.9 GB |
| 4k, ncmoe 25, no cache | 40–45 | 38.5–42.5 | 1.8–2.0 s | 1.84–1.85 s | 28–33 | 29.3–32.3 | no cache | 7.4 GB |
| 4k, ncmoe 32, cache 1.9 GB | 60–70 | **74.1–74.2** | 1.8–2.0 s | 1.86–1.87 s | 40–47 | 45.9 | 90.1% | 7.5 GB |
| 4k, ncmoe 40, cache 2.0 GB | 55–68 | **70.8–70.9** | 1.9–2.1 s | 1.99–2.00 s | 38–46 | 43.4 | 87.1% | 5.5 GB |
| 4k, ncmoe 40, cache 3.8 GB | 70–78 | 76.2–76.3 | 1.9–2.1 s | 1.92 s | 44–50 | 46.2 | 96.2% | 7.3 GB |
| 4k, ncmoe 40, cache 3.8 GB, CPU share 0.25 | probe ±3 (73–79) | **68.2–68.6** | same | 1.93–1.95 s | same | 44.5–44.8 | 95.5% | 7.3 GB |
| 28k, `--fit on` (baseline) | | 42 | | 26.8–26.9 s | | 7.0 | no cache | 6.9 GB |
| 28k, ncmoe 25, no cache | 35–42 | 35.9–38.0 | 13–16 s | 13.02–13.04 s | 10–12 | 10.9–11.2 | no cache | 7.4 GB |
| 28k, ncmoe 40, cache 3.8 GB | 60–70 | **74.3** | 13–16 s | 13.90–13.92 s | 13–15 | 13.7 | 95.5% | 7.3 GB |
| Strata, 4k, drafter off (for reference) | | 85.1–87.2 | | 1.41–1.43 s | | 58.0–58.5 | | 7.1 GB |
| Strata, 28k, default (for reference) | | 88.1–90.2 | | 8.43–8.54 s | | 18.5–20.8 | | 7.2 GB |

What this says:

1. **The MoE cache doubles llama.cpp's decode speed** (38–42 → 76 tok/s at 4k, 36–38 → 74 at 28k). Decode clears
   the 50 tok/s target. End-to-end output throughput does not (46 at 4k): with 222 tokens out, the 1.9 s TTFT is 40%
   of each request.
2. **The cache size matters less than predicted.** 2.0 GB of cache (20% of the host experts) still hits 87%, and
   decode only loses 5 tok/s against 3.8 GB. The experts used in generation are concentrated: few experts carry most
   of the routing.
3. **Whole layers on the GPU + a smaller cache (ncmoe 32, 1.9 GB) is as good as all-cache**: 74 vs 76 tok/s, and the
   fastest TTFT of the cache arms.
4. **Moving cache misses to the CPU hurts** (CPU share 0.25: −8 tok/s). At 96% hits a token has about 13 misses over
   40 layers; uploading one 1 MB expert costs ~40 µs on the bus, while a CPU expert computation makes the GPU wait for
   the CPU. Prediction wrong in direction.
5. **The cache does not help prompt processing at 4k** (TTFT 1.84 s without vs 1.92 s with): prompt batches only read
   it. With ncmoe 40 more expert bytes live on the host, and the cache serves part of them from VRAM (6.8 GB of
   device-to-device copies per prompt in the Nsight trace below) instead of PCIe, which roughly cancels out.
6. **Decode barely slows from 4k to 28k context** (76 → 74): the expert weights, not attention, dominate a token's
   cost at this size.
7. **The runs are deterministic.** With temperature 0 and AIPerf's fixed seed, each arm's three restarts produced the
   same cache counters to the unit, and decode varies by under 0.2 tok/s. The `--fit on` baseline still spreads
   33–39 across restarts after removing cache hits; not investigated.
8. Output length differs between arms (222–247 tokens median, natural EOS): different kernels and batch sizes change
   the floating-point results enough to change where the model stops. Decode speed and TTFT are not affected by this;
   output tok/s slightly is.

**Tuned llama.cpp against Strata, same file, similar expert-cache size** (llama.cpp 3,798 MiB = 3.71 GiB, Strata
3.52 GiB = 3,797 experts): Strata is ahead by 13% in decode at 4k with its drafter off (86 vs 76) and by 20% at 28k with
its drafter on (89 vs 74); its TTFT is 26% lower at 4k (1.42 vs 1.92 s) and 39% lower at 28k (8.5 vs 13.9 s). Tuning
took llama.cpp from the `--fit on` baseline 2× in decode (36 → 76 at 4k, 42 → 74 at 28k) and 2× in TTFT (3.8 → 1.9 s,
26.9 → 13.9 s). So most of the gap in the earlier baselines was llama.cpp's defaults, not the engine.

### 2026-12-08 13:58: Nsight Systems, tuned llama.cpp against Strata

Runs `moecache-iq2-4k-nsys` (llama.cpp ncmoe 25 no cache, and ncmoe 40 + 3.8 GB cache; `-ub 2048`, pinned) and
`strata-nsys-iq2-4k` (Strata default and drafter off), all 4k in / 64 out, 3 requests + 1 warmup. Breakdown by
`scripts/nsys_phases.py` (now also counts device-to-device copies), means over the 3 measured requests. Strata ran
under `nsys` like llama-server; the profile follows the process tree, so its engine was traced.

| | Prefill wall | GPU kernels | Host→GPU | GPU busy | GPU idle | Decode per token | GPU kernels per token | Host→GPU per token |
|---|---|---|---|---|---|---|---|---|
| llama.cpp, ncmoe 25, no cache | 1.87 s | 1.31 s | 8.0 GB, 0.30 s | 1.60 s | 0.27 s | 24.6 ms | 10.6 ms | 2 MB |
| llama.cpp, ncmoe 40, cache 3.8 GB | 1.92 s | 1.33 s | 7.1 GB (+6.8 GB VRAM→VRAM), 0.28 s | 1.61 s | 0.31 s | 13.7 ms | 11.6 ms | 14 MB |
| Strata, drafter off | 1.41 s | 1.27 s | 10.5 GB, 0.39 s | 1.34 s | 0.06 s | 10.9 ms | 10.1 ms | 4 MB |

1. **Prefill: Strata overlaps its weight copies with compute; llama.cpp does not.** Strata moves *more* bytes (10.5 vs
   7–8 GB) but its GPU is busy 1.34 s for 1.27 s of kernels + 0.39 s of copies: 0.32 s of copies run under kernels.
   In llama.cpp busy = kernels + copies, and the GPU also idles 0.3 s between them. Kernel time is close (1.27 vs
   1.31–1.33 s). That accounts for the 0.5 s TTFT gap.
2. **Decode: both are now GPU-bound, Strata's kernels are 1.5 ms/token faster** (10.1 vs 11.6 ms), and llama.cpp
   still has ~2 ms per token of uploads and idle time (14 MB/token of cache misses vs Strata's 4 MB). Without the
   cache, llama.cpp's GPU worked 10.6 ms and waited 14 ms for the CPU.
3. Strata's own log per request (`data/strata-nsys-iq2-4k/expert-cache-stats.txt`): 88–94% of expert lookups served
   from VRAM after the first request (77–78% on the first), plus 0.4–3% "of the routed experts over PCIe". By the
   comment in Strata's `server.py` (#588), the hit rate is the VRAM share and the PCIe share is experts the GPU read
   over the bus; I have not checked where the remaining 5–10% are computed (likely the CPU).
4. With AIPerf's synthetic prompts Strata's drafter makes no difference in this trace (decode 0.64–0.70 s per 64
   tokens both ways), consistent with the drafter results at 11:05: it pays on code edits, not on random text.

Figures: `figures/moe-cache.png`, `figures/tools-tuned.png`, `figures/nsight-llama-vs-strata.png`.

### 2026-12-08 14:16–15:38: clean reruns (unique prompts, one test at a time, 90 s idle between tests)

Why: some Grafana windows overlapped another test (the drafter check sat inside `pcie-iq2-4k-nsys` and
`strata-nodraft-iq2-4k`; the 4k and 28k MoE-cache arms were interleaved), and the two-tool baselines and the
no-profiler PCIe arms still had AIPerf's warmup-prompt reuse (filtered, but with fewer requests). Scripts
`scripts/clean-reruns.sh` and `scripts/clean-reruns-2.sh`; every rerun lands in `<run>-r2`, originals untouched;
48 runs, none failed. New: `strata-nodraft-iq2-28k` (Strata at 28k with the drafter off, the like-for-like 28k row).
Ranges are min to max over restarts, cache misses only (now 8 of 8 requests at 4k, 4 of 4 at 28k).

| Run | Decode, original | Decode, rerun | TTFT, original | TTFT, rerun | Output tok/s, original | Output tok/s, rerun |
|---|---|---|---|---|---|---|
| llama.cpp ncmoe 40 + 3.8 GB cache, 4k | 76.2–76.3 | 76.3–76.5 | 1.92 s | 1.91–1.92 s | 46.2 | 46.2–46.3 |
| llama.cpp ncmoe 32 + 1.9 GB cache, 4k | 74.1–74.2 | 74.2 | 1.86–1.87 s | 1.86–1.87 s | 45.9 | 45.8–45.9 |
| llama.cpp ncmoe 40 + 2.0 GB cache, 4k | 70.8–70.9 | 70.8–70.9 | 1.99–2.00 s | 1.99 s | 43.4 | 43.4–43.5 |
| llama.cpp 3.8 GB cache, CPU share 0.25, 4k | 68.2–68.6 | 68.3–68.6 | 1.93–1.95 s | 1.92–1.93 s | 44.5–44.8 | 44.8–44.9 |
| llama.cpp ncmoe 25, no cache, 4k | 38.5–42.5 | 35.8–42.3 | 1.84–1.85 s | 1.84–1.85 s | 29.3–32.3 | 25.4–31.6 |
| llama.cpp ncmoe 40 + 3.8 GB cache, 28k | 74.3 | 74.3 | 13.90–13.92 s | 13.92–13.93 s | 13.7 | 13.6 |
| llama.cpp ncmoe 25, no cache, 28k | 35.9–38.0 | 36.0–42.5 | 13.02–13.04 s | 13.01–13.10 s | 10.9–11.2 | 11.1–11.5 |
| llama.cpp `--fit on`, 4k | 33.2–39.4 | 33.9–35.3 | 3.79–3.88 s | 3.81–3.88 s | 20.5–22.5 | 21.1–22.3 |
| llama.cpp `--fit on`, 28k | 41.7–42.2 | 36.4–42.1 | 26.83–26.93 s | 26.69–26.75 s | 6.9–7.0 | 7.1–7.3 |
| Strata default, 4k | 94.0–102.9 | 91.9–98.6 | 1.35–1.38 s | 1.40–1.46 s | 62.1–62.9 | 60.4–62.3 |
| Strata drafter off, 4k | 85.1–87.2 | 87.8–97.3 | 1.41–1.43 s | 1.40–1.43 s | 58.0–58.5 | 58.8–63.3 |
| Strata default, 28k | 88.1–90.2 | 91.5–100.6 | 8.43–8.54 s | 8.38–8.44 s | 18.5–20.8 | 18.4–22.0 |
| Strata drafter off, 28k | (new) | 88.6–95.1 | | 8.39–8.48 s | | 19.1–21.0 |

PCIe arms without the profiler (`pcie-iq2-4k-r2`, 1 restart, 3 requests of 64 tokens): TTFT 3.66 s (`-ub 512` mmap,
was 3.78), 2.19 s (`-ub 2048` mmap, was 2.23), 2.70 s (`-ub 512` pinned, same), 1.87 s (`-ub 2048` pinned, was 1.89),
**16.3 s with `--no-op-offload` (was 20.9 s)**. Decode in these short runs moved by up to ±20% (34 to 48 tok/s).

What this says:

1. **GPU-bound llama.cpp is reproducible to the unit**: every MoE-cache arm gives the same cache counters and decode
   within 0.2 tok/s, hours apart.
2. **Work that runs on the CPU is not**: decode without the cache (CPU computes 25 layers of experts) spreads by ±10
   to 20% between restarts, and CPU-only prompt processing (`--no-op-offload`) changed by 22%. On a laptop the CPU and
   GPU share one cooling system; the CPU's turbo depends on what ran before. Not measured directly (no CPU clock log).
3. **Strata varies by about ±5 to 10% with the GPU's starting temperature**: in every set, the first run after idle
   (GPU at 48 to 51 C) is the fastest (102.9, 97.3, 98.6, 100.6 tok/s) and runs starting at 59 to 70 C are slower. The
   original drafter-off runs all started at 70 C (right after other tests), hence 85 to 87. Strata's expert-cache hit
   rates were not higher in the faster runs. Strata draws up to the 115 W limit; tuned llama.cpp stays near 90 W.
   Hypothesis: clocks drop with temperature and power (not flagged as throttling by NVML). Prometheus at 15 s is too
   coarse to show it; tested next with a 0.5 s `nvidia-smi` log (`scripts/thermal-check.sh`).
4. Conclusions unchanged: the MoE cache doubles llama.cpp's decode; Strata stays ahead (decode 88 to 97 drafter off
   at 4k vs 76; 89 to 95 vs 74 at 28k); TTFT gap unchanged (1.4 vs 1.9 s, 8.4 vs 13.9 s).
5. Protocol for the article: compare engines under the same thermal conditions and say which; report ranges over
   restarts, not single runs.

### 2026-12-08 15:38–15:50: thermal check (results), and the Nsight reruns

Prediction (written at 15:30, in the handoff): if Strata's spread is a thermal or power clock reduction, runs that
start cold are faster *and* show a higher SM clock than runs that start hot; llama.cpp tuned does not move.

`scripts/thermal-check.sh`, runs `thermal-strata-4k` (drafter off) and `thermal-llama-4k` (`-ncmoe 40` + 3.8 GB
cache), 4k workload, `nvidia-smi` every 0.5 s (`data/thermal-check/smi.csv`). **Protocol bug:** nvidia-smi on this
driver prints the temperature with decimals (`62.94`), so the integer test in `cool()` failed and only the first
Strata run started cold; every "cold" run after it started at 62 to 68 C without waiting. The six runs per engine are
therefore one cold start plus five warm ones. Busy samples = GPU utilization of 50% or more.

| Run | GPU at start | Decode | TTFT | Mean SM clock (busy) | Mean power (busy) | Mean temp (busy) |
|---|---|---|---|---|---|---|
| Strata cold-0 | 47.0 C | 96.7 | 1.46 s | 2,460 MHz | 90.4 W | 72.2 C |
| Strata cold-1, cold-2, hot-0..2 | 62.5 to 68.0 C | 88.3 to 90.3 | 1.41 to 1.45 s | 2,455 to 2,504 MHz | 91.0 to 93.7 W | 78.4 to 81.8 C |
| llama.cpp, all six | 63.6 to 68.2 C | 76.2 to 76.3 | 1.92 to 1.93 s | 2,592 to 2,626 MHz | 89.6 to 91.3 W | 78.0 to 80.4 C |

1. **The effect holds**: the run from idle is 8% faster (96.7 vs 88.3 to 90.3), the same pattern as every earlier set
   (first runs after idle: 102.9, 97.3, 98.6, 100.6). Warm runs are stable among themselves (88 to 90).
2. **The mechanism I predicted is wrong**: the mean SM clock is the same in the fast and slow Strata runs, and mean
   power is about 91 W, well under the 115 W limit. Strata hits the software power cap reason (`0x4`) in 13 to 25 of
   about 80 busy samples per run, llama.cpp never; the cold run shows no `0x20` samples, the warm ones 2 to 8. Neither
   is large enough to explain 8%.
3. CPU side (Prometheus, 15 s): CPU package temperature averaged 83 C in the cold run against 96 to 99 C in the warm
   ones, but the mean CPU frequency does not order the runs. Strata's log leaves 5 to 10% of expert lookups neither in
   VRAM nor over PCIe (likely computed on the CPU), which would make it sensitive to the CPU's thermal state. Not
   proven: no per-core clock log at sub-second resolution.
4. **For the article**: compare on a warm machine (Strata drafter off 88 to 90 at 4k, 89 to 92 at 28k; llama.cpp tuned
   76.3 and 74.3: Strata ahead by 15 to 24%), and state the first-run effect and that its cause is not identified.
5. A fixed cold-start rerun (`thermal-check-2.sh`) was queued at 15:44 and stopped at 15:51 before any request ran
   (another process was active on gaia at the same time); its partial `runs/thermal-check-2/smi.csv` holds only idle
   samples.

Nsight reruns (`pcie-iq2-4k-nsys-r2`, exported at 15:55, `data/pcie-iq2-4k-nsys-r2/phases.jsonl`, 3 requests per arm
instead of 2) reproduce the original trace: 23.9 GB per prompt at `-ub 512` and 8.0 GB at `-ub 2048`, copy bandwidth
23.2 to 26.7 GB/s, kernels 1.30 to 1.51 s, GPU idle 1.15 s with mmap against 0.33 s pinned (was 1.27 and 0.40).
Decode 24.5 to 26.9 ms per token, GPU busy 10.6 to 10.7 ms. `pcie-breakdown.png` now reads the rerun.

### 2026-12-08 15:54–18:21: final matrix, cold vs sustained (headline data for part 1)

Prediction (15:30, before the run): Strata is slower when it starts hot, tuned llama.cpp does not move.

`scripts/final-matrix.sh`: 4 configs (llama.cpp `--fit on`; llama.cpp tuned = `-ncmoe 40` + `--moe-cache-mib 3800`,
`-ub 2048`, `--load-mode none`, q8_0 KV, 8 threads; Strata default; Strata `--suffix-draft 0`) x 2 workloads (4k and
28k, same AIPerf scenario as the baselines) x 5 rounds, order rotated per round. `cold`: GPU cooled to 50 C or less
before every run (fixed integer test), into `runs/final-cold` (15:54 to 17:20). `sustained`: one discarded Strata
heat-soak run (`runs/final-heatsoak`), then the same 40 runs back to back into `runs/final-sustained` (17:21 to
18:20). 80/80 ok. Logs `runs/final-matrix-logs/{gpu,cpu}.csv` (0.5 s and 1 s). Busy = GPU utilization 50% or more.

Median over 5 runs [min to max]; decode = 1000 / ITL p50; TTFT p50; output = AIPerf output token throughput.

| Config | Protocol | Decode tok/s | TTFT | Output tok/s | GPU at start | SM clock (busy, median) | Power (busy) | CPU pkg | CPU MHz |
|---|---|---|---|---|---|---|---|---|---|
| llama `--fit`, 4k | cold | 36.5 [35.1 to 38.8] | 3.78 s | 22.5 | 44 to 51 C | 2,175 | 59 W | 95 C | 2,249 |
| | sustained | 36.1 [32.8 to 36.8] | 3.81 s | 21.9 | 67 to 68 C | 2,160 | 60 W | 96 C | 2,226 |
| llama `--fit`, 28k | cold | 38.7 [32.8 to 41.9] | 26.65 s | 7.2 | 50 to 51 C | 2,205 | 66 W | 92 C | 2,052 |
| | sustained | 35.8 [30.3 to 40.3] | 26.74 s | 6.8 | 61 to 63 C | 2,197 | 67 W | 94 C | 2,031 |
| llama tuned, 4k | cold | 76.4 [76.3 to 76.5] | 1.91 s | 46.2 | 50 to 51 C | 2,640 | 89 W | 91 C | 2,003 |
| | sustained | 76.3 [76.2 to 76.3] | 1.92 s | 46.1 | 61 to 68 C | 2,632 | 90 W | 94 C | 1,997 |
| llama tuned, 28k | cold | 74.4 [74.3 to 74.4] | 13.89 s | 13.7 | 51 C | 2,670 | 103 W | 92 C | 1,919 |
| | sustained | 74.3 [74.2 to 74.4] | 13.93 s | 13.6 | 63 to 66 C | 2,647 | 104 W | 95 C | 1,944 |
| Strata default, 4k | cold | 100.6 [98.7 to 103.2] | 1.38 s | 64.9 | 50 to 51 C | 2,572 | 97 W | 91 C | 2,942 |
| | sustained | 90.3 [88.2 to 93.5] | 1.40 s | 59.2 | 62 to 66 C | 2,580 | 94 W | 95 C | 2,773 |
| Strata default, 28k | cold | 99.1 [97.8 to 100.7] | 8.39 s | 18.5 | 50 to 51 C | 2,482 | 113 W | 91 C | 2,181 |
| | sustained | 91.7 [91.6 to 92.4] | 8.55 s | 21.0 | 68 C | 2,415 | 104 W | 96 C | 2,224 |
| Strata no draft, 4k | cold | 95.3 [92.0 to 96.1] | 1.41 s | 61.8 | 50 to 51 C | 2,572 | 94 W | 92 C | 2,970 |
| | sustained | 88.9 [87.2 to 89.0] | 1.43 s | 58.9 | 66 to 68 C | 2,572 | 92 W | 95 C | 2,791 |
| Strata no draft, 28k | cold | 96.9 [95.7 to 97.1] | 8.41 s | 21.0 | 50 to 51 C | 2,475 | 113 W | 91 C | 2,229 |
| | sustained | 88.1 [85.4 to 89.4] | 8.62 s | 19.4 | 68 to 69 C | 2,392 | 102 W | 96 C | 2,257 |

1. **Prediction confirmed.** Strata loses 7 to 10% decode when the machine is hot, in all four Strata cells, and the
   cold and sustained ranges do not overlap. Tuned llama.cpp moves by 0.1 tok/s. TTFT barely moves for anyone
   (Strata +1 to 2%).
2. **Mechanism, still not identified, and different per workload.** At 28k the sustained Strata runs have a lower SM
   clock (2,415 vs 2,482 MHz, -3%) and lower power (103 vs 113 W); the dominant throttle reason changes from software
   power cap (`0x4`) cold to software thermal slowdown (`0x20`) sustained. At 4k the SM clock is identical (2,572 to
   2,580) and power is under the limit, yet decode drops 7 to 10%; the mean CPU clock is 6% lower (2,942 to 2,773 MHz)
   with the CPU package at 95 vs 91 C. Strata runs the CPU harder than llama.cpp tuned (about 2,950 vs 2,000 MHz
   mean). Consistent with the 15:38 entry: a CPU-side or memory-side share of Strata's decode slows when the shared
   cooling is saturated. Not proven; GPU memory clock is fixed at 12,001 MHz in all runs.
3. **The CPU is hot in every run** (91 to 96 C package mean), even "cold" ones: the cold protocol cools the GPU, not
   the CPU. The laptop shares one cooling system.
4. **Drafter:** +5% at 4k cold (100.6 vs 95.3), +2% at 4k sustained, +2 to 4% at 28k. Small; output tok/s at 28k is
   not ordered (18.5 vs 21.0 cold).
5. **Headline for the article**: Strata 89 to 101 tok/s decode vs tuned llama.cpp 74 to 76 vs `--fit` 36 to 39.
   Strata leads tuned llama.cpp by 16 to 32% depending on heat; tuned llama.cpp is 1.9 to 2.1x `--fit` and does not care
   about heat. Report both protocols.

### 2026-12-08 20:45: UD-IQ4_XS file check (prep for part 3: Strata only, 256k, code review; part 2 stays the BoTorch search over both engines)

Part 2 candidate quant: UD-IQ4_XS, which Strata's Qwen4 catalog runs as a GGUF build
(`qwen4_family.GGUF_BUILDS`: UD-Q4_K_XL, UD-IQ4_XS, UD-IQ3_XXS, Q5/Q6/Q8). UD-Q3_K_XL is not in that list, and SC117
publishes no UD-IQ3_XXS, so "Q3" on Strata would be an untested custom build.

| Shard (`~/gguf` on gaia) | Size | Downloaded (Paris) | Local SHA-256 = Hub `main` (`adc42b50ad`) | Last Hub change |
|---|---|---|---|---|
| `UD-IQ4_XS-00001-of-00002` | 20.52 GB | 2026-12-07 23:31 | `7cfc30e5159a6734…` yes | `d1875049ba`, 2026-12-07 16:59 UTC, "Sync official 2026-12-07 Qwen4 MTP weights (UD-IQ4_XS)" |
| `UD-IQ4_XS-00002-of-00002` | 11.52 GB | 2026-12-07 23:39 | `419b93856e79a6f2…` yes | `ea2d97abe1`, 2026-12-05 (tier added); same bytes as every tier's part 2 |

The local shard 1 is the post-MTP-update file (downloaded 6.5 h after the sync). Qwen's second MTP update (`c93e56b887`,
2026-12-08 06:25 UTC) is not synced by SC117 as of `adc42b50ad`.

SC117's model card quality figures do not rank the quants: its "KLD" and "ΔPPL" compare each abliterated tier with the
official file of the *same* quant (the abliteration's cost, 0.035 to 0.040 for all tiers), on a 4-chunk 5-domain
corpus. Its code PPL even orders UD-Q3_K_XL (3.669) behind UD-IQ2_XS (3.630) and UD-Q2_K_XL (3.614), which on 4
chunks is noise. IQ2_XS vs IQ4_XS quality has to be measured here: KLD against UD-Q8_K_XL (`llama-perplexity
--kl-divergence`) on a code corpus, plus a planted-bug review set.

MTP on Strata 0.2.29 for a UD GGUF build does not read the draft layer from shard 1: setup builds it from Qwen's own
BF16 MTP tensors (`tools/mtp_fetch.py` → `mtp_pack.py` → `mtp_rt.py`, about 1.7 GB fetched) pinned at
`Qwen/Qwen4-35B-A3B@e45bb9529f` (`qwen4_family.HF_REVISION`), the first 2026-12-07 update. Qwen's second update
(`c93e56b887`) is not in Strata yet. The drafter is the official, not abliterated, head: every draft is verified, so
text is unchanged, but acceptance (and so the speedup) may be a little lower than on the official model. Our IQ2_XS
install has no drafter (`--mtp off`); turning MTP on means re-running setup with the fetch.

### 2026-12-08 21:30: where Strata keeps the PLE table (probe)

Question for part 3: can the PLE table (`per_layer_token_embd`, GGUF part 2, 11.5 GB) be read from the NVMe instead of
RAM, to free memory? Probe (`ple_probe.sh`, IQ2_XS 32k profile, one 42-token prompt, 128 tokens out): the engine
process (`strata-host`) maps part 2 with `mmap`; it is file-backed page cache, not copied, not locked (`VmLck` 0,
`VmPin` 0, smaps `Locked` 0). After evicting the file from the page cache (`posix_fadvise DONTNEED`, `fincore` 0 B),
the whole 10.7 GiB is resident again by the time the server is ready (14 s): the engine reads the full table at
load. Engine RSS 26.8 GB = 14.7 GB anonymous (host experts and buffers) + 11.6 GB file (the PLE) + 0.55 GB shmem.
The CUDA build has no switch for it: `--ple-io` (direct reads through `PleReader`/`DirectFile`) is passed only on
Strix Halo (`STRATA_HALO_Q4=1`), `--ple-ram` is in the ignored-flag list.

So "PLE from NVMe" means capping the engine's memory (a cgroup `MemoryHigh` under `systemd-run --user --scope`) so the
kernel evicts PLE pages and faults rows back in from the NVMe on demand. A token touches one row of the table, so the
working set is the rows of the tokens a workload uses, a small share of the table. Prediction: about 9 to 10 GB of
RAM freed at a cap of anonymous + 1 to 2 GB, decode unchanged once warm, and TTFT of a long cold prompt a little
higher (host-side PLE gather waits on page faults). Risk: readahead or the load-time full read fighting the cap.

### 2026-12-08 21:50–22:15: part 2 design, first multi-turn try at 256k then 128k

Part 2 design (agreed): constrained BoTorch search over both engines, UD-IQ2_XS, same settings on both sides where
they exist (context, 8-bit KV, one slot, prompt cache on, MTP weights of the same 2026-12-07 update, greedy, thinking
off), workload close to daily coding use: multi-turn conversations whose later turns reuse the prompt cache. Context
first 256k, then **131072 (128k)** after llama.cpp failed to load at 256k (compute buffer of 2.6 GB with `-ub 2048`,
out of VRAM even with no MoE cache).

Setup: Strata re-installed with `--mtp on` (log `runs/strata-setup-iq2-mtp.log`): it fetched Qwen's BF16 MTP tensors
(1.72 GB) and built `prepared/UD-IQ3_XXS/mtp-rt`; the run config gains `qwen4_mtp`, `qwen4_mtp_mode`,
`qwen4_mtp_spec` (default 3), engine args unchanged; the MTP-off config is kept as `*.mtp-off.json`. `tune.py` gains
`--turns N` (AIPerf `--conversation-turn-mean N --conversation-turn-stddev 0`), `--mtp-spec N` (llama.cpp
`--spec-type draft-mtp --spec-draft-n-max N`; Strata `qwen4_mtp_mode/spec`) and passes `--ctx` to Strata as
`--max-context`. Script `scripts/multiturn-trial.sh`, per-turn table `scripts/turns.py`.

Workload: `--turns 4 --isl 16000 --osl 256 --requests 8 --warmup 1` (2 measured conversations growing 16k → 65k;
AIPerf sends the model's real answers back as history). Both engines reuse the cache: each turn processes only its
~16k new tokens (`usage_prompt_cache_read_tokens` = the previous turns). AIPerf rejects `--warmup 0` (my first fit
probe failed on that, so the first llama.cpp runs had no MoE cache and are discarded).

llama.cpp at 128k, part-1 settings (`--n-cpu-moe 40`, q8_0, `-ub 2048`, `--load-mode none`, 8 threads): the largest
MoE cache that answers is 2000 MiB (2400 loads at 7.7 GB, then cuBLAS fails on the first request). With MTP (3 draft
tokens) the draft context takes about 2 GB, so no MoE cache fits at all.

| 128k, 4 turns × 16k (2 conversations) | VRAM after load | TTFT per 16k turn | Decode, tok/s |
|---|---|---|---|
| llama.cpp, MoE cache 2000 MiB, MTP off | 7.3 GB | 7.6 to 8.6 s | 66 to 71 |
| llama.cpp, no MoE cache, MTP 3 | 7.3 GB | 8.2 to 9.3 s | 29 to 53 (acceptance 0.52 to 1.0) |
| Strata, MTP off | 7.1 GB | 4.6 to 5.4 s | 70 to 99 |
| Strata, MTP 3 | 7.1 GB | 5.6 to 6.3 s | 88 to 107 |
| (Strata, 256k, MTP off) | | 5.6 to 6.2 s | 66 to 85, one turn 152 |

Readings: (1) decode barely moves with depth (16k → 65k) on either engine. (2) Strata MTP adds 10 to 20% decode and
about 1 s of TTFT per 16k turn (the draft layer reads the prompt too). (3) llama.cpp MTP at 128k on 8 GB is a trade
against the MoE cache; the search needs the draft's own settings (`-ctkd/-ctvd q8_0`, `--spec-draft-n-ubatch`) to
make it fit. (4) Draft acceptance on AIPerf's synthetic prose ranges 0.52 to 1.0 and one Strata turn ran at 152
tok/s: synthetic text is not code, an argument for a coding dataset in the real search.

### 2026-12-08 22:40: part 2 protocol (review sessions, Pareto search), predictions written before the runs

Workload: `scripts/build_review_sessions.py` builds 4 code-review conversations from llama.cpp commits (public, MIT):
turn 1 = the source files of the directories the commit touches, at its parent, plus the diff and "review this pull
request" (53 to 55k tokens, counted with the model's vocabulary through `llama-tokenize`); turns 2 to 4 = short
follow-ups (corrected code, a test, a 6-bullet summary) with output caps 768, 768, 384 (turn 1: 1024). Session 1
(`c56be864f`) is the warmup; measured: `951d465f5` (moe-cache code move), `108f73adf` (grammar left factoring),
`d8c8cc4d9` (server MCP cancel). AIPerf `--custom-dataset-type multi_turn --dataset-sampling-strategy sequential`,
`--requests 12 --warmup 1`, greedy, natural end of sequence.

`tune.py` additions: `--dataset`, per-turn metrics from `profile_export.jsonl` (`first_ttft_p50_s`,
`followup_ttft_max_s`, `followup_out_tps`, `session_out_tps`, `decode_p50`, `followup_cached_share`), and
`search --pareto`: two objectives, follow-up output tok/s (up) and first-turn TTFT (down), constraint follow-up TTFT
<= 5 s, Optuna's BoTorch sampler (qNEHVI with constraints) after 8 Sobol points, first trial = the known-good setting.
Spaces (held equal: 128k, 8-bit KV, one slot, prompt cache, greedy, thinking off, same MTP weights):

| llama.cpp | Strata |
|---|---|
| `--n-cpu-moe` 36 to 40; `--moe-cache-mib` 0 to 2800 (step 200); `--moe-cache-cpu-share` 0 to 0.5; `-ub` 512 to 2048; load mode mmap / none; MTP draft tokens 0 to 4; draft KV f16 / q8_0; draft `-ub` 256 to 2048. Fixed: q8_0 KV, 8 threads | `--expert-cache` 1000 to 3400 experts (auto: 2615 without MTP, 1504 with); prompt chunk 1024 to 8192; CPU pool workers 0 (default) to 23; suffix drafter on / off; MTP draft tokens 0 to 4. Fixed: int8 KV |
| seed: part 1 tuned with a 2000 MiB cache (the largest that fits 128k) | seed: 2600 experts, chunk 4096, defaults |

Budget: Bayesian 25 trials per engine, random control 15 per engine (same seed trial), engines alternating
(`scripts/p2-search.sh`). Repeatability first (`scripts/repeat-check.sh`: each seed 3 times, interleaved).

Predictions:
1. Both engines clear 50 tok/s of follow-up output; Strata 85 to 105 (MTP 2 or 3 on the front), llama.cpp 65 to 85.
2. First-turn TTFT (54k): Strata 15 to 20 s, llama.cpp 25 to 30 s; Strata's MTP adds 2 to 4 s to it.
3. llama.cpp's front is MoE cache vs MTP: with q8_0 draft KV and a small draft `-ub`, MTP 2 to 3 fits beside a
   1000 to 1400 MiB cache and beats MTP off by 5 to 15%. Without those draft settings MTP loses (as at 22:15).
4. The Bayesian search reaches a larger hypervolume than random on llama.cpp (larger, constrained space, many OOM
   points); on Strata the two are close, because Strata's defaults are already near the front.

## Other published comparisons, and how this study moderates them

Read 2026-12-08 for the article (subsection "How do these results compare with other published benchmarks?").

**SOTAAZ, "Strata vs llama.cpp on the same Qwen3.8-Flash-Next file"**
(https://sotaaz.com/post/strata-qwen-flash-next-llamacpp-en, measured 2026-10-05). Qwen3.8-Flash-Next IQ2_XS (125B,
6B active), NVIDIA A100 80GB + EPYC 7742; condition B holds both engines to about 12 GiB of VRAM. Strata decode 62.9
vs llama.cpp 23.4 tok/s (2.7x), 29K prompt read 2,726 vs 275 tok/s (about 10x). No score difference (GSM8K,
HumanEval, COCO pointing); Strata defaults repeat byte for byte at temperature 0 on only 12 of 30 questions under the
12 GiB split (fixed by its reproducibility switches, at a decode cost). Their setup, and what this study says about it:

| Their setup | This study |
|---|---|
| llama.cpp `-ngl 99 --n-cpu-moe 42`, `-lm mmap`, default `-ub` | mmap + `-ub 512` is the slow configuration: pinned (`--load-mode none`) + `-ub 2048` halved TTFT (3.78 to 1.89 s), the MoE cache doubled decode |
| llama.cpp `d89651a` (2026-10-05) | the MoE cache was added in `d6cf9acb2` on 2026-10-07 (#29887); `git merge-base --is-ancestor` confirms `d89651a` lacks it. `--load-mode none` and `-ub` exist in `d89651a` (behavior there not checked) |
| Strata MTP drafting on (`--spec 4`), KV int8; llama.cpp no drafting, KV f16 | no MTP in either engine, KV int8 vs q8_0; Strata's suffix drafter adds 2 to 6% on these prompts |
| gap 2.7x decode, 7 to 10x prompt | out of the box 2.5 to 2.8x decode, about 3x TTFT; after tuning 17 to 30% decode, 1.35 to 1.65x TTFT |

Reading: same direction (Strata faster on a small VRAM budget); the size of their gap mostly reflects llama.cpp's
default offload. Quality and Strata repeatability were not tested here; their results on those stand.

**llama.cpp discussion 15180, "llama.cpp vs vllm performance comparison"** (Johannes Gaessler, 2025-08-08,
https://github.com/ggml-org/llama.cpp/discussions/15180). Dense Qwen 2.5 3B fully in VRAM, RTX 4090 clock limited to
1,350 MHz, 6 independent runs averaged per point. One request at a time: llama.cpp needed 93.6 to 100.2% of vLLM's
time per request; 16 parallel: 99.2 to 125.6%. Relevance: when the model fits in VRAM, llama.cpp's single-stream speed
matches a serving engine, so the gaps here come from experts in system RAM. A fixed clock would remove most of the
thermal effect of the final matrix; this study kept default clocks (as the laptop is used) and reports cold and
sustained runs. Locking the clock (`nvidia-smi -lgc`, needs root) is an option for part 2.

## Grafana and Nsight Systems: what each one shows

Written 2026-12-08 for the article (section "What does NVIDIA Nsight Systems show that Grafana does not?").
Grafana shows how much and when; Nsight Systems shows why. Grafana plots counters: the driver reports how busy the
GPU was and how many bytes crossed PCIe, Prometheus samples them every 15 s, Grafana draws the averages. Nsight
Systems records a timeline: every GPU kernel, every copy and every CUDA call from the CPU, each with start and end
times, so the gaps can be attributed.

| Question | Grafana, 15 s samples | Nsight Systems, one traced prompt | Source |
|---|---|---|---|
| Is the GPU busy? | a share of time per sample: 39% | 1.52 s kernels, 0.95 s copies, 1.26 s idle in a 3.78 s prompt | baseline Grafana capture; entry 11:10, `-ub 512` mmap arm |
| How fast is PCIe? | an average per sample: peaks around 9 GB/s | 23 to 27 GB/s while copying, 24 GB per prompt | entries 11:00 and 11:10 |
| Why is the GPU idle? | not visible | 1.89 s of host time inside `cudaMemcpyAsync`, staging pageable memory; `srcKind` labels each copy pageable or pinned | entry 11:10, `nsys_phases.py` |
| Do copies overlap kernels? | not visible | no: GPU busy = kernels + copies in every arm | entry 11:10, point 6 |
| What does a generated token wait for? | not visible | 10.6 ms GPU busy in a 25 ms token; the rest waits for CPU expert compute | entry 11:10, point 7; r2 rerun |
| Does heat slow the runs down? | yes: 80 runs over 2.5 h, throttle reasons included (`grafana-throttle-final-cold-vs-sustained.png`) | not practical: a trace covers a few requests | final matrix entry |

Grafana values come from the llama.cpp default-configuration baseline; trace values from one 4k prompt with
`--n-cpu-moe 25`, `-ub 512`, mmap. Practice: use Grafana to find where and when to look and to catch slow effects
(heat), then a trace to find what to change. Here the dashboard said "PCIe", the trace said "pageable memory", and
the fix was `--load-mode none`, not a faster bus.

## Grafana screenshots

Taken automatically with headless Chrome (`scripts/grafana_shots.py`, Playwright, a read-only Grafana token
passed as `$GRAFANA_TOKEN` and never written to the repo; Grafana has no image-renderer plugin). Each run's window comes
from its `trials.jsonl`, plus one minute either side. Two dashboards: "NVIDIA GPU Metrics" (`grafana-gpu-<run>.png`)
and "Node Exporter - single host" for gaia (`grafana-node-<run>.png`). Gauges and stats show the value at the end of the window, so the pad is cut where a
neighbouring run starts or ends (otherwise a gauge shows the next run). I rearranged the GPU dashboard on
2026-12-08 (PCIe throughput and memory allocation in the top row); the script grows the browser to the dashboard's
full height so every row is drawn, and all runs were re-captured with the new layout. Rule: **one window per test,
the same on both dashboards.** The script computes it once per run, checks that Grafana kept `from`/`to` after loading, stamps it
on top of each image (Europe/Paris, the time zone of both machines and of the dashboards), and records it in
`figures/grafana-windows.json`.

| Run | Window |
|---|---|
| `smoke-q2-16k` | 07:39–07:41 |
| `smoke-q2-32k` | 08:10–08:12 |
| `phase1-4k` | 08:12:37–08:18:59 |
| `phase1-28k` | 08:18:59–08:27:56 |
| `search-botorch-4k` | 08:27:56–09:25:32 |
| `smoke-iq2-32k` | 10:25:55–10:29:40 |
| `smoke-parity-iq2-32k` | 10:30:53–10:33:34 |
| `base-strata-iq2-4k` | 10:32:36–10:36:16 |
| `base-llama-iq2-4k` | 10:36:16–10:41:32 |
| `base-strata-iq2-28k` | 10:41:32–10:44:44 |
| `base-llama-iq2-28k` | 10:44:44–10:52:02 |
| `pcie-iq2-4k` | 10:51:47–10:54:53 |
| `pcie-iq2-4k-nsys` | 10:54:53–10:57:21 |
| `strata-nodraft-iq2-4k` | 10:56:21–11:01:08 (the first minute is the end of the drafter check, also Strata) |
| `probe-moecache` | 13:29:14–13:31:30 |
| `moecache-job` (`moecache-iq2-4k` + `moecache-iq2-28k`) | 13:30:35–13:58:41; the 4k and 28k arms ran interleaved in one job, so they share one window |
| `moecache-iq2-4k-nsys` | 13:58:41–13:59:47 |
| `strata-nsys-iq2-4k` | 13:59:39–14:01:48 |
| `final-cold` | 15:53:47 to 17:20:58; 40 runs, GPU cooled to 50 C before each, so the gaps between runs are the cooldowns. Throttle history: only SW Power Cap blips |
| `final-sustained` | 17:21:53 to 18:21:56; 40 back-to-back runs after the heat-soak run. Throttle history shows SW Thermal Slowdown bars next to SW Power Cap: the visual for the thermal paragraph. The gauges show the end of the window (idle), not the run |

`figures/grafana-windows.json` has the exact millisecond values.

After each new run: `GRAFANA_TOKEN=… <venv>/bin/python scripts/grafana_shots.py <run>`. Interleaved runs: `<name>=<run>+<run>` captures them as one window.

## Figures for the article

Regenerate with `python3 scripts/make_figures.py` from this folder (reads `data/` and the local Prometheus).

| File | Shows | Status |
|---|---|---|
| `figures/search-progress.png` | each trial's score, best so far, the baseline band, failed loads, Sobol then GP phase | done |
| `figures/search-prompt-vs-decode.png` | per trial: time to first token against decode speed, colored by `-ub`; the 50 tok/s target line | done |
| `figures/search-noise.png` | repeated settings: the spread between runs is as large as the gain | done |
| `figures/telemetry-phase1-4k.png`, `-phase1-28k.png`, `-search-botorch-4k.png` | GPU utilization, VRAM, power, SM clock, PCIe host→GPU, CPU busy | done |
| `figures/grafana-gpu-<run>.png`, `grafana-node-<run>.png` | both Grafana dashboards during each run | done |
| `figures/tools-baseline.png` | both tools, own configuration: decode, TTFT, output tok/s at 4k and 28k, one dot per run, cache misses only; from the final matrix, cold runs | done |
| `figures/telemetry-base-*.png` | the four baselines' GPU and CPU telemetry | done |
| `figures/moe-cache.png` | llama.cpp cache arms at 4k: decode, TTFT, output tok/s, one dot per restart, against `--fit on` | done |
| `figures/tools-tuned.png` | llama.cpp `--fit on` and tuned (MoE cache) against Strata (drafter off and default), 4k and 28k; from the final matrix, cold runs filled, sustained runs hollow | done |
| `figures/thermal-cold-vs-sustained.png` | final matrix decode per run, cold start against sustained, every configuration and workload | done |
| `figures/grafana-throttle-final-cold-vs-sustained.png` | Grafana GPU dashboard, throttle-reasons panel cropped from the `final-cold` and `final-sustained` captures, stacked: cold shows only SW Power Cap, sustained adds SW Thermal Slowdown (crop of the 2,400 px captures, box x 23 to 1195, y 1221 to 1549) | done |
| `figures/nsight-llama-vs-strata.png` | prefill and one decoded token split into kernels / exposed copies / idle, llama.cpp tuned vs Strata (Nsight Systems) | done |
| `figures/pcie-breakdown.png` | llama.cpp prefill split into kernels / weight copies / GPU idle, and a decoded token split into GPU busy / waiting for the CPU (Nsight Systems) | done |

Observation from the telemetry, to check with Nsight Systems: during the baseline, PCIe host→GPU traffic spikes to
about 9 GB/s while CPU load stays around 12% of 24 cores (4 threads). Hypothesis: for prompt batches llama.cpp copies
the CPU-held expert weights to the GPU and computes there, so prompt processing is bound by PCIe, and generation by the
CPU threads. If confirmed, that explains why `-ub 2048` (fewer, larger copies) halved the time to first token.
