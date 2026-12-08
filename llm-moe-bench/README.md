# llm-moe-bench: llama.cpp and Strata on an 8 GB laptop GPU

Raw data, scripts, figures and lab notebook behind the article "Tuning a 35B MoE Model on an 8 GB NVIDIA Laptop GPU,
Part 1" on pepitedata.com. One model file, two inference engines, one laptop, December 2026.

## Hardware and software

| Item | Value |
|---|---|
| Laptop | ASUS ROG Strix G16 (G615LP), Intel Core Ultra 9 275HX (24 cores), 96 GB RAM |
| GPU | NVIDIA GeForce RTX 5070 Laptop GPU, 8 GB, PCIe 5.0 x16, CUDA 13.5 |
| Model | `Qwen4-35B-A3B-abliterated-UD-IQ2_XS` (Hugging Face `SC117/Qwen4-35B-A3B-abliterated-UD-GGUF`), 32k context |
| Engines | llama.cpp commit `307ffd874`; Strata 0.2.29 (https://github.com/Niko1221/Strata) |
| Load generator | NVIDIA AIPerf 0.14.0 |
| Profiler | NVIDIA Nsight Systems 2026.6.1 |
| Telemetry | Prometheus (15 s) with `nvidia_gpu_exporter` and node exporter; Grafana; `nvidia-smi` at 0.5 s for the thermal check |

## Method

- `scripts/tune.py` starts one server (llama.cpp or Strata) with the flags under test, waits for health, runs one
  AIPerf workload, stops the server and appends one line to `trials.jsonl`.
- Workloads: 4,096 tokens in / 256 out (8 measured requests, 2 warmup) and 28,672 in / 256 out (4 + 1); concurrency 1;
  temperature 0; natural end of sequence. Three server restarts per setting in the supporting experiments; the final
  matrix (`scripts/final-matrix.sh`) runs each of 4 configurations 5 times per workload under two thermal protocols:
  cold (GPU cooled to 50 C or less before every run) and sustained (back to back after one discarded warm-up run).
- Metrics, computed by `clean()` in `scripts/make_figures.py` from the per-request records, prompt-cache hits removed:
  decode = 1 / median inter-token latency; TTFT median; output tok/s = all output tokens / all request time.
- A prediction is written in `NOTEBOOK.md` before each run; results are recorded next to it.
- Nsight Systems traces are split per request into prefill and decode, GPU kernels, copies and idle time by
  `scripts/nsys_phases.py` (`data/<run>/phases.jsonl`).

## Runs and their status

| Run (folder in `data/`) | What | Status |
|---|---|---|
| `smoke*`, `phase1-*`, `search-botorch-4k` | first smoke tests, automatic-fit baseline and a 25-trial BoTorch search on an older Q2_K_XL file | history only: AIPerf reused warmup prompts (prompt-cache hits), no MoE cache |
| `base-{strata,llama}-iq2-{4k,28k}` | both engines, default configuration | superseded by `-r2` |
| `base-{strata,llama}-iq2-{4k,28k}-r2` | same, unique prompt per request, 90 s idle between tests | superseded by the final matrix for the headline |
| `strata-suffix-draft{,-r2}` | Strata's suffix drafter on and off, three prompts, output compared by hash | used |
| `strata-nodraft-iq2-4k{,-r2}`, `strata-nodraft-iq2-28k` | Strata with the drafter off (like-for-like with llama.cpp) | `-r2` and `28k` used |
| `pcie-iq2-4k{,-r2}`, `pcie-iq2-4k-nsys{,-r2}` | llama.cpp prompt processing: `-ub`, pinned memory, op offload, with and without Nsight | `-r2` used |
| `probe-moecache`, `moecache-iq2-{4k,28k}{,-r2}` | llama.cpp `--moe-cache-mib` arms | `-r2` used (identical to the originals) |
| `moecache-iq2-4k-nsys`, `strata-nsys-iq2-4k` | Nsight traces, tuned llama.cpp against Strata | used |
| `thermal-{strata,llama}-4k`, `thermal-check/smi.csv` | decode against GPU starting temperature, 0.5 s `nvidia-smi` log | first thermal check; see the notebook for a protocol bug in the cool-down step |
| `final-cold`, `final-sustained`, `final-heatsoak`, `final-matrix-logs` | final matrix: llama.cpp `--fit on`, llama.cpp tuned, Strata default, Strata drafter off, 4k and 28k, 5 runs each, cold and sustained protocols; the heat-soak run is discarded | **headline data of the article** |

Why the `-r2` reruns: the first runs reused warmup prompts and some Grafana windows overlapped another test. The
reruns use one prompt per request and an idle gap around each test. `NOTEBOOK.md` compares every rerun with its
original.

## Reproduce

1. Build llama.cpp at commit `307ffd874` with CUDA; install Strata 0.2.29 and run
   `strata install --gguf-dir <dir>` on the same GGUF (command in `NOTEBOOK.md`, 09:50 entry).
2. `python -m venv .venv && .venv/bin/pip install "aiperf[botorch]==0.14.0"`.
3. Run a setting, e.g. tuned llama.cpp:
   `tune.py --backend llama --model iq2 --ctx 32768 --isl 4096 --osl 256 --requests 8 --warmup 2 --out runs/x run
   --kv-type q8_0 --threads 8 --threads-batch 8 --ubatch-log2 11 --load-mode none --n-cpu-moe 40 --moe-cache-mib 3800`.
   The shell scripts in `scripts/` are the exact job files that produced each run. Paths to the binaries and model
   files at the top of `tune.py` need adjusting.
4. Figures: `python3 scripts/make_figures.py` from this folder (the `telemetry-*` charts need a Prometheus with the
   same exporters). Final matrix table with the GPU and CPU state of each run: `python3 scripts/final_analysis.py --runs`.

## Data dictionary

| File | Content |
|---|---|
| `data/<run>/trials.jsonl` | one line per server start: tag, engine, flags, server command, host state before, `t_start`/`t_end` (Unix s), AIPerf summary metrics, VRAM |
| `data/<run>/requests-<tag>.jsonl` | AIPerf per-request records (`profile_export.jsonl`): TTFT, inter-token latency, token counts, prompt-cache tokens |
| `data/<run>/moecache-stats.txt` | llama.cpp MoE cache counters at server shutdown (hits, misses, hit rate, MiB uploaded) |
| `data/<run>/expert-cache-stats.txt` | Strata's per-request log line: tok/s, expert cache hit rate, share of experts read over PCIe |
| `data/<run>/phases.jsonl` | Nsight Systems split per request and phase: wall, kernels, host-to-GPU bytes and time, GPU busy |
| `data/<run>/results.jsonl` | drafter check: prompt, drafter on/off, drafted and accepted tokens, decode, text hash |
| `data/final-matrix-logs/gpu.csv`, `cpu.csv` | final matrix: `nvidia-smi` every 0.5 s (temperature, power, SM and memory clock, utilization, clock event reasons) and CPU package temperature and mean core clock every 1 s |
| `data/thermal-check/smi.csv` | `nvidia-smi` every 0.5 s: temperature, power, SM and memory clock, utilization, clock event reasons |
| `figures/` | charts (`make_figures.py`) and Grafana dashboard captures (`grafana_shots.py`, one window per test) |

