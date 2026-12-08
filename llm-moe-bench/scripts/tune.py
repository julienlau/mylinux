#!/usr/bin/env python3
"""Tune llama-server flags with Bayesian optimization (BoTorch, through Optuna) and NVIDIA AIPerf as the benchmark.

AIPerf's own adaptive search tunes the *load* (concurrency, rate). This script tunes the *server*: each trial starts
llama-server with the proposed flags, waits for the model to load, runs one fixed AIPerf workload, stops the server
and returns a score. Same sampler family as AIPerf's planner (BoTorch GP after a Sobol start).

Subcommands:
  run       one configuration, flags given on the command line (optionally under Nsight Systems)
  baseline  the automatic fit (--fit on), repeated
  search    Bayesian (botorch) or random search over the flag space, same budget for both

Everything goes under --out: one directory per trial (server log, AIPerf artifacts), trials.jsonl, study.db.
"""
import argparse, json, os, signal, subprocess, sys, time, urllib.request
from pathlib import Path

HOME = Path.home()
LLAMA = HOME / "src/llama.cpp/build/bin/llama-server"
MODELS = {"q2": HOME / "gguf/Qwen4-35B-A3B-abliterated-UD-Q2_K_XL-00001-of-00002.gguf",
          "iq4": HOME / "gguf/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf",
          "iq2": HOME / "gguf/Qwen4-35B-A3B-abliterated-UD-IQ2_XS-00001-of-00002.gguf"}
MODEL = MODELS["q2"]
MODEL_KEY = "q2"
AIPERF = HOME / "src/llm-tuning/.venv/bin/aiperf"
NSYS = Path("/opt/nvidia/nsight-systems/2026.6.1/bin/nsys")
CTX = 32768           # fixed per experiment (--ctx), not a tuning parameter
N_LAYERS = 40         # block_count is 41, but blk.40 is the MTP (nextn) layer, unused by llama-server
N_CPUS = os.cpu_count() or 24
PORT = 8790           # not 8777, which belongs to llama-server.service
BACKEND = "llama"     # llama | strata (--backend)
STRATA = HOME / ".local/bin/strata"
STRATA_PROFILES = {"iq2": HOME / "src/strata/strata-qwen4-35b-a3b-custom-sc117-abliterated-ud-iq2-xs.json"}
MODEL_NAME = "qwen4"  # llama-server ignores it; Strata gets the model_name of its run config


def set_arg(args, flag, value):
    """Replace the value of `flag` in an engine argv, or append the pair."""
    args = list(args)
    if flag in args:
        args[args.index(flag) + 1] = str(value)
    else:
        args += [flag, str(value)]
    return args


def strata_cmd(p, fit, tdir):
    """Strata: a copy of setup's run config with the engine flags under test, served on our port."""
    global MODEL_NAME
    cfg = json.loads(STRATA_PROFILES[MODEL_KEY].read_text())
    MODEL_NAME = cfg.get("model_name", MODEL_NAME)
    if not fit:            # fit = Strata's own choice, the run config as setup wrote it
        flags = {"vram_reserve_mib": "--vram-reserve-mib", "prefill": "--prefill", "kv": "--kv",
                 "pool_workers": "--pool-workers", "expert_cache": "--expert-cache", "suffix_draft": "--suffix-draft"}
        for k, flag in flags.items():
            if p.get(k) is not None:
                cfg["args"] = set_arg(cfg["args"], flag, p[k])
    prof = Path(tdir) / "profile.json"
    prof.write_text(json.dumps(cfg, indent=1))
    return [str(STRATA), "serve", "--profile", str(prof), "--host", "127.0.0.1", "--port", str(PORT), "--offline"]


# ---------------------------------------------------------------- server
def server_cmd(p, fit=False, tdir="."):
    if BACKEND == "strata":
        return strata_cmd(p, fit, tdir)
    cmd = [str(LLAMA), "-m", str(MODEL), "-c", str(CTX), "-np", "1", "-fa", "on",
           "--reasoning", "off", "--metrics", "--host", "127.0.0.1", "--port", str(PORT)]
    if fit:  # baseline: let llama.cpp place layers itself, context stays fixed because -c is set
        return cmd + ["--fit", "on"]
    ub = 2 ** p["ubatch_log2"]
    return cmd + ["--fit", "off", "-ngl", "999", "--n-cpu-moe", str(p["n_cpu_moe"]),
                  "-ctk", p["kv_type"], "-ctv", p["kv_type"],
                  "-b", str(max(2048, ub)), "-ub", str(ub),
                  "-t", str(p["threads"]), "-tb", str(p["threads_batch"]),
                  "--load-mode", p.get("load_mode", "mmap")] + ([] if p.get("op_offload", True) else ["--no-op-offload"]) \
        + (["--moe-cache-mib", str(p["moe_cache_mib"]), "--moe-cache-cpu-share", str(p.get("moe_cache_cpu_share", 0.0)),
            "-lv", "4"] if p.get("moe_cache_mib") else [])  # -lv 4: the cache logs its size and hit rate at INFO


def gpu_mem_used():
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,temperature.gpu,clocks.sm",
                          "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip()
    used, temp, sm = (round(float(x)) for x in out.split(","))
    return {"vram_used_mib": used, "gpu_temp_c": temp, "sm_clock_mhz": sm}


def wait_gpu_free(limit_mib=600, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if gpu_mem_used()["vram_used_mib"] < limit_mib:
            return
        time.sleep(1)


def wait_healthy(proc, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1)
    return False


def stop(proc):
    if proc.poll() is None:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


# ---------------------------------------------------------------- benchmark
def aiperf_cmd(a, art_dir):
    eos = ["--extra-inputs", "ignore_eos:true"] if a.eos == "ignore" else []   # Strata's chat API has no ignore_eos
    return [str(AIPERF), "profile", "-m", MODEL_NAME, "--url", f"http://127.0.0.1:{PORT}",
            "--endpoint-type", "chat", "--streaming",
            "--tokenizer", "builtin", "--use-server-token-count",   # token counts from the server (Qwen tokens)
            "--isl", str(a.isl), "--isl-stddev", "0", "--osl", str(a.osl), "--osl-stddev", "0",
            "--extra-inputs", "temperature:0", *eos,                 # greedy on both tools; --osl is the cap
            "--concurrency", "1", "--request-count", str(a.requests),
            "--num-conversations", str(a.requests + a.warmup),     # one fresh prompt per request: no prompt-cache hits
            "--warmup-request-count", str(a.warmup), "--random-seed", "42",
            "--gpu-telemetry", "pynvml", "--ui-type", "none", "--artifact-dir", str(art_dir)]


def find_metric(obj, tag, stat):
    """AIPerf's JSON export nests metrics by tag; search for it instead of hard-coding the layout."""
    if isinstance(obj, dict):
        if tag in obj and isinstance(obj[tag], dict) and stat in obj[tag]:
            return obj[tag][stat]
        for v in obj.values():
            r = find_metric(v, tag, stat)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_metric(v, tag, stat)
            if r is not None:
                return r
    return None


METRICS = [("output_token_throughput", "avg"), ("time_to_first_token", "p50"), ("time_to_first_token", "p95"),
           ("inter_token_latency", "p50"), ("inter_token_latency", "p95"), ("request_latency", "p50"),
           ("input_sequence_length", "avg"), ("output_sequence_length", "avg")]


def read_metrics(art_dir):
    files = sorted(Path(art_dir).rglob("*aiperf*.json"))
    if not files:
        return {}
    data = json.loads(files[-1].read_text())
    return {f"{t}_{s}": find_metric(data, t, s) for t, s in METRICS}


# ---------------------------------------------------------------- one trial
def evaluate(a, params, tag, fit=False, nsys_out=None):
    tdir = Path(a.out) / tag
    tdir.mkdir(parents=True, exist_ok=True)
    wait_gpu_free()
    rec = {"tag": tag, "backend": BACKEND, "eos": a.eos, "model": MODEL.name, "ctx": CTX, "params": params, "fit": fit, "host_before": host_state(), "t_start": time.time()}
    cmd = server_cmd(params, fit, tdir)
    if nsys_out:  # trace from launch, sample only while AIPerf runs (nsys start/stop below)
        cmd = [str(NSYS), "launch", "--session-new=tune", "-t", "cuda,nvtx,osrt,cublas", *cmd]
    rec["server_cmd"] = cmd
    log = open(tdir / "server.log", "w")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        t0 = time.time()
        if not wait_healthy(proc, a.load_timeout):
            log.flush()
            tail = (tdir / "server.log").read_text(errors="replace")[-3000:]
            rec.update(ok=False, reason="load failed or timed out", log_tail=tail)
            return rec
        rec["load_s"] = round(time.time() - t0, 1)
        rec["gpu_after_load"] = gpu_mem_used()
        if nsys_out:
            subprocess.run([str(NSYS), "start", "--session=tune", "-o", nsys_out, "--force-overwrite=true",
                            "-s", "process-tree", "--cpuctxsw", "process-tree"], check=True)
        r = subprocess.run(aiperf_cmd(a, tdir / "aiperf"), capture_output=True, text=True)
        if nsys_out:
            subprocess.run([str(NSYS), "stop", "--session=tune"], check=False)
        (tdir / "aiperf.log").write_text(r.stdout + r.stderr)
        rec["gpu_after_bench"] = gpu_mem_used()
        rec["metrics"] = read_metrics(tdir / "aiperf")
        rec["ok"] = r.returncode == 0 and rec["metrics"].get("output_token_throughput_avg") is not None
        if not rec["ok"]:
            rec["reason"] = f"aiperf exit {r.returncode}"
        return rec
    finally:
        stop(proc)
        log.close()
        rec["t_end"] = time.time()
        with open(Path(a.out) / "trials.jsonl", "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps({k: rec.get(k) for k in ("tag", "ok", "reason", "load_s", "params", "metrics")}), flush=True)


def host_state():
    load = open("/proc/loadavg").read().split()[:3]
    mem = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in open("/proc/meminfo")
           if l.startswith(("MemAvailable", "SwapFree", "SwapTotal"))}
    return {"loadavg": load, "mem_mib": mem, **gpu_mem_used()}


# ---------------------------------------------------------------- search
def suggest(trial):
    # Narrowed from the smoke tests at 16k and 32k (NOTEBOOK.md, 2026-12-08):
    # at 32k, 26 (q8_0) or 27 (f16) layers of experts on the CPU is the edge; a smaller -ub may allow a bit more.
    return {"n_cpu_moe": trial.suggest_int("n_cpu_moe", 22, N_LAYERS),
            "kv_type": trial.suggest_categorical("kv_type", ["f16", "q8_0"]),
            "ubatch_log2": trial.suggest_int("ubatch_log2", 8, 11),       # 256 .. 2048
            "threads": trial.suggest_int("threads", 4, N_CPUS),
            "threads_batch": trial.suggest_int("threads_batch", 4, N_CPUS),
            "load_mode": trial.suggest_categorical("load_mode", ["mmap", "none"])}


def search(a):
    import optuna
    from optuna_integration import BoTorchSampler

    if a.sampler == "botorch":
        sampler = BoTorchSampler(n_startup_trials=a.startup, seed=a.seed,
                                 independent_sampler=optuna.samplers.QMCSampler(qmc_type="sobol", seed=a.seed),
                                 constraints_func=lambda t: t.user_attrs.get("constraint", [1.0]))
    else:
        sampler = optuna.samplers.RandomSampler(seed=a.seed)
    study = optuna.create_study(study_name=f"{a.sampler}-s{a.seed}", direction="maximize", sampler=sampler,
                                storage=f"sqlite:///{Path(a.out).resolve()}/study.db", load_if_exists=True)

    def objective(trial):
        p = suggest(trial)
        rec = evaluate(a, p, f"{a.sampler}-s{a.seed}-t{trial.number:03d}")
        m = rec.get("metrics") or {}
        if not rec["ok"]:
            # Failed load (usually out of VRAM) or failed run: worst score, flagged infeasible.
            trial.set_user_attr("constraint", [1.0])
            trial.set_user_attr("reason", rec.get("reason"))
            return 0.0
        ttft = m.get("time_to_first_token_p95") or 0.0
        trial.set_user_attr("constraint", [ttft - a.ttft_p95_max if a.ttft_p95_max else -1.0])
        for k, v in m.items():
            trial.set_user_attr(k, v)
        trial.set_user_attr("load_s", rec.get("load_s"))
        return m["output_token_throughput_avg"]

    study.optimize(objective, n_trials=a.budget)
    feasible = [t for t in study.trials if t.value and t.user_attrs.get("constraint", [1])[0] <= 0]
    if feasible:
        best = max(feasible, key=lambda t: t.value)
        print("BEST", json.dumps({"value": best.value, "params": best.params}))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", choices=["llama", "strata"], default="llama")
    ap.add_argument("--eos", choices=["natural", "ignore"], default="natural",
                    help="natural: stop at end of sequence or --osl (both tools); ignore: force --osl tokens (llama.cpp only)")
    ap.add_argument("--model", default="q2", help="q2 (UD-Q2_K_XL), iq4 (UD-IQ4_XS), iq2 (UD-IQ2_XS) or a GGUF path")
    ap.add_argument("--ctx", type=int, default=32768, help="context size, fixed for a whole experiment")
    ap.add_argument("--out", default="runs/default")
    ap.add_argument("--isl", type=int, default=4096)
    ap.add_argument("--osl", type=int, default=256)
    ap.add_argument("--requests", type=int, default=8)
    ap.add_argument("--warmup", type=int, default=2)
    ap.add_argument("--load-timeout", type=int, default=900)
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="one configuration")
    r.add_argument("--n-cpu-moe", type=int, default=N_LAYERS)
    r.add_argument("--kv-type", default="q8_0")
    r.add_argument("--ubatch-log2", type=int, default=9)
    r.add_argument("--threads", type=int, default=8)
    r.add_argument("--threads-batch", type=int, default=N_CPUS)
    r.add_argument("--load-mode", default="mmap", choices=["mmap", "none"])
    r.add_argument("--no-op-offload", dest="op_offload", action="store_false",
                   help="llama.cpp: compute host-held weights on the CPU even for prompt batches")
    r.add_argument("--moe-cache-mib", type=int, default=0, help="llama.cpp: GPU cache for the CPU-held experts")
    r.add_argument("--moe-cache-cpu-share", type=float, default=0.0)
    for f in ("--vram-reserve-mib", "--prefill", "--strata-kv", "--pool-workers", "--expert-cache", "--suffix-draft"):
        r.add_argument(f, default=None, help="Strata engine flag (--backend strata)")
    r.add_argument("--fit", action="store_true", help="ignore the flags above, use llama.cpp's automatic fit")
    r.add_argument("--nsys", action="store_true", help="run the server under Nsight Systems, capture during AIPerf")
    r.add_argument("--tag", default=None)

    b = sub.add_parser("baseline", help="automatic fit, repeated")
    b.add_argument("--repeats", type=int, default=3)

    s = sub.add_parser("search")
    s.add_argument("--sampler", choices=["botorch", "random"], default="botorch")
    s.add_argument("--budget", type=int, default=25)
    s.add_argument("--startup", type=int, default=6, help="Sobol points before the GP takes over")
    s.add_argument("--seed", type=int, default=0)
    s.add_argument("--ttft-p95-max", type=float, default=None, help="ms; set it from the baseline")

    a = ap.parse_args()
    global MODEL, CTX, BACKEND, MODEL_KEY
    CTX, BACKEND, MODEL_KEY = a.ctx, a.backend, a.model
    MODEL = MODELS.get(a.model, Path(a.model))
    Path(a.out).mkdir(parents=True, exist_ok=True)
    if a.cmd == "run":
        p = {"n_cpu_moe": a.n_cpu_moe, "kv_type": a.kv_type, "ubatch_log2": a.ubatch_log2,
             "threads": a.threads, "threads_batch": a.threads_batch, "load_mode": a.load_mode,
             "op_offload": a.op_offload, "moe_cache_mib": a.moe_cache_mib, "moe_cache_cpu_share": a.moe_cache_cpu_share}
        if a.backend == "strata":
            p = {"vram_reserve_mib": a.vram_reserve_mib, "prefill": a.prefill, "kv": a.strata_kv,
                 "pool_workers": a.pool_workers, "expert_cache": a.expert_cache,
                 "suffix_draft": a.suffix_draft}
        tag = a.tag or ("fit" if a.fit else "run") + time.strftime("-%Y%m%d-%H%M%S")
        evaluate(a, p, tag, fit=a.fit, nsys_out=str(Path(a.out).resolve() / tag / "nsys") if a.nsys else None)
    elif a.cmd == "baseline":
        for i in range(a.repeats):
            evaluate(a, {}, f"baseline-{i}", fit=True)
    else:
        search(a)


if __name__ == "__main__":
    main()
