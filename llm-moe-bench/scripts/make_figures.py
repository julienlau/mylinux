#!/usr/bin/env python3
"""Figures for the bench notebook, from data/<run>/trials.jsonl and the local Prometheus (same data as Grafana).

usage: python3 scripts/make_figures.py            (run from llm-moe-bench)
Writes figures/*.png. Colors: the dataviz reference palette, light mode.
"""
import json, re, urllib.parse, urllib.request
from datetime import datetime
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
INK, INK2, GRID, BAND = "#191919", "#666666", "#e6e6e6", "#ededed"
SEQ = ["#b9d6f6", "#7fb1ec", "#3f8ae2", "#1a5fb4"]          # one hue, light -> dark (ubatch 256 .. 2048)
PROM = "http://localhost:9090"
GPU = 'instance="gaia:9835"'
NODE = 'instance="gaia:9100"'
OUT = Path("figures")
plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.edgecolor": GRID, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
                     "figure.dpi": 150, "savefig.bbox": "tight"})


def load(run):
    return [json.loads(l) for l in open(f"data/{run}/trials.jsonl")]


def requests(run, tag):
    """AIPerf's per-request records of one trial, measured phase only, without prompt-cache hits (AIPerf reused the
    warmup prompts at the end of every run before tune.py set --num-conversations; the server then answered from its
    prompt cache)."""
    rows = [json.loads(l) for l in open(f"data/{run}/requests-{tag}.jsonl")]
    rows = [r for r in rows if r["metadata"]["phase_name"] == "profiling"]
    val = lambda r, k: r["metrics"].get(k, {}).get("value") or 0
    return [r for r in rows if val(r, "usage_prompt_cache_read_tokens") < 0.5 * val(r, "input_sequence_length")]


def clean(run, tag):
    """TTFT median (s), decode tok/s (1 / median ITL) and output tok/s (all output tokens / all request time), cache
    misses only."""
    rs = requests(run, tag)
    val = lambda r, k: r["metrics"][k]["value"]
    med = lambda xs: sorted(xs)[len(xs) // 2] if len(xs) % 2 else sum(sorted(xs)[len(xs) // 2 - 1:len(xs) // 2 + 1]) / 2
    return {"n": len(rs), "ttft_s": med([val(r, "time_to_first_token") for r in rs]) / 1000,
            "decode_tps": 1000 / med([val(r, "inter_token_latency") for r in rs]),
            "out_tps": sum(val(r, "output_sequence_length") for r in rs) / sum(val(r, "request_latency") for r in rs) * 1000,
            "osl": sum(val(r, "output_sequence_length") for r in rs) / len(rs)}


def caption(ax, text):
    ax.set_title(text, loc="left", fontsize=11, color=INK, pad=10)


# ------------------------------------------------------------ search progress
def search_progress():
    rows, base = load("search-botorch-4k"), load("phase1-4k")
    b = [r["metrics"]["output_token_throughput_avg"] for r in base]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ax.axhspan(min(b), max(b), color=BAND, zorder=0)
    ax.text(24.6, (min(b) + max(b)) / 2, "baseline\n(auto fit, 3 runs)", va="center", ha="left", color=INK2, fontsize=8.5)
    ax.axvline(5.5, color=INK2, lw=1, ls=(0, (3, 3)))
    ax.text(2.5, 29.3, "6 Sobol points", ha="center", color=INK2, fontsize=8.5)
    ax.text(15, 29.3, "Gaussian process proposes", ha="center", color=INK2, fontsize=8.5)
    best, xs, ys, fx = 0, [], [], []
    bx, by = [], []
    for i, r in enumerate(rows):
        if r["ok"]:
            v = r["metrics"]["output_token_throughput_avg"]
            xs.append(i); ys.append(v); best = max(best, v)
        else:
            fx.append(i)
        bx.append(i); by.append(best if best else None)
    ax.step(bx, by, where="post", color=ORANGE, lw=2, label="best so far")
    ax.scatter(xs, ys, s=36, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3, label="trial (one run)")
    ax.scatter(fx, [3] * len(fx), marker="x", s=40, color=INK2, zorder=3, label="failed to load (out of VRAM)")
    ax.set_xlim(-0.8, 27.5); ax.set_ylim(0, 30.5)
    ax.set_xlabel("trial"); ax.set_ylabel("output tokens/s (4k in, 256 out)")
    ax.legend(loc="lower right", frameon=False, fontsize=8.5)
    caption(ax, "BoTorch search over llama-server flags, 25 trials (Qwen4-35B-A3B UD-Q2_K_XL, 32k context)")
    fig.savefig(OUT / "search-progress.png"); plt.close(fig)


# ------------------------------------------------------------ prompt vs decode
def prompt_vs_decode():
    rows = [r for r in load("search-botorch-4k") if r["ok"]]
    base = load("phase1-4k")
    fig, ax = plt.subplots(figsize=(8, 4.4))
    for k, ub in enumerate((256, 512, 1024, 2048)):
        pts = [r for r in rows if 2 ** r["params"]["ubatch_log2"] == ub]
        ax.scatter([r["metrics"]["time_to_first_token_p50"] / 1000 for r in pts],
                   [1000 / r["metrics"]["inter_token_latency_p50"] for r in pts],
                   s=40, color=SEQ[k], edgecolor="white", linewidth=1.5, zorder=3, label=f"-ub {ub}")
    ax.scatter([r["metrics"]["time_to_first_token_p50"] / 1000 for r in base],
               [1000 / r["metrics"]["inter_token_latency_p50"] for r in base],
               s=48, marker="D", color=ORANGE, edgecolor="white", linewidth=1.5, zorder=3, label="baseline (auto fit)")
    ax.axhline(50, color=INK2, lw=1, ls=(0, (3, 3)))
    ax.text(7.3, 50.8, "target 50 tok/s", ha="right", color=INK2, fontsize=8.5)
    slow = [r for r in rows if r["params"]["threads"] >= 18]
    for r in slow:
        ax.annotate(f'-t {r["params"]["threads"]}', (r["metrics"]["time_to_first_token_p50"] / 1000,
                    1000 / r["metrics"]["inter_token_latency_p50"]), xytext=(6, -2), textcoords="offset points",
                    color=INK2, fontsize=8)
    ax.set_xlim(0, 7.6); ax.set_ylim(0, 55)
    ax.set_xlabel("time to first token, median (s)"); ax.set_ylabel("decode tokens/s (1 / ITL median)")
    ax.legend(loc="lower right", frameon=False, fontsize=8.5, title="physical batch", title_fontsize=8.5)
    caption(ax, "The search sped up prompt processing, not decoding")
    fig.savefig(OUT / "search-prompt-vs-decode.png"); plt.close(fig)


# ------------------------------------------------------------ noise
def noise():
    s = load("search-botorch-4k")
    groups = [("baseline (auto fit)", [r["metrics"]["output_token_throughput_avg"] for r in load("phase1-4k")]),
              ("trials 13 and 16 (same flags)", [s[13]["metrics"]["output_token_throughput_avg"], s[16]["metrics"]["output_token_throughput_avg"]]),
              ("trials 22 and 24 (same flags)", [s[22]["metrics"]["output_token_throughput_avg"], s[24]["metrics"]["output_token_throughput_avg"]])]
    fig, ax = plt.subplots(figsize=(8, 2.6))
    for y, (name, vals) in enumerate(reversed(groups)):
        ax.plot([min(vals), max(vals)], [y, y], color=GRID, lw=6, solid_capstyle="round", zorder=1)
        ax.scatter(vals, [y] * len(vals), s=44, color=BLUE, edgecolor="white", linewidth=1.5, zorder=3)
        ax.text(max(vals) + 0.25, y, f"{min(vals):.1f}–{max(vals):.1f}", va="center", color=INK2, fontsize=8.5)
    ax.set_yticks(range(len(groups))); ax.set_yticklabels([g[0] for g in reversed(groups)])
    ax.set_xlim(20, 29.5); ax.set_ylim(-0.6, len(groups) - 0.4); ax.grid(axis="y", visible=False)
    ax.set_xlabel("output tokens/s (4k in, 256 out), one dot per run")
    caption(ax, "Same settings, different runs: the spread is as large as the gain")
    fig.savefig(OUT / "search-noise.png"); plt.close(fig)


# ------------------------------------------------------------ telemetry from Prometheus
def prom(query, start, end, step=15):
    q = urllib.parse.urlencode({"query": query, "start": start, "end": end, "step": step})
    d = json.load(urllib.request.urlopen(f"{PROM}/api/v1/query_range?{q}", timeout=30))["data"]["result"]
    if not d:
        return [], []
    v = d[0]["values"]
    return [datetime.fromtimestamp(float(t)) for t, _ in v], [float(x) for _, x in v]


PANELS = [("GPU utilization (%)", f"100 * nvidia_smi_utilization_gpu_ratio{{{GPU}}}"),
          ("VRAM used (GiB)", f"nvidia_smi_memory_used_bytes{{{GPU}}} / 2^30"),
          ("GPU power (W)", f"nvidia_smi_power_draw_watts{{{GPU}}}"),
          ("SM clock (MHz)", f"nvidia_smi_clocks_current_sm_clock_hz{{{GPU}}} / 1e6"),
          ("PCIe host → GPU (MB/s)", f"nvidia_smi_pcie_throughput_rx_bytes_per_second{{{GPU}}} / 1e6"),
          ("CPU busy, all 24 cores (%)", f'100 * (1 - avg(rate(node_cpu_seconds_total{{{NODE},mode="idle"}}[1m])))')]


def telemetry(run, title, pad=30):
    rows = load(run)
    t0, t1 = min(r["t_start"] for r in rows) - pad, max(r["t_end"] for r in rows) + pad
    fig, axes = plt.subplots(len(PANELS), 1, figsize=(8, 9.5), sharex=True)
    for ax, (name, q) in zip(axes, PANELS):
        ts, vs = prom(q, t0, t1)
        ax.plot(ts, vs, color=BLUE, lw=2)
        for r in rows:                                          # one band per server run
            ax.axvspan(datetime.fromtimestamp(r["t_start"]), datetime.fromtimestamp(r["t_end"]), color=BAND, zorder=0)
        ax.set_ylabel(name, rotation=0, ha="left", va="bottom", labelpad=0)
        ax.yaxis.set_label_coords(0, 1.02)
        ax.set_ylim(bottom=0)
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    axes[0].set_title(title + "\n(grey: benchmark window, back-to-back server runs; 15 s samples)", loc="left", fontsize=11, pad=22)
    fig.savefig(OUT / f"telemetry-{run}.png"); plt.close(fig)


# ------------------------------------------------------------ two tools, same file
TOOLS = [("strata", "Strata (own config)", BLUE), ("llama", "llama.cpp (--fit on)", ORANGE)]
WORKLOADS = [("4k", "4k in"), ("28k", "28k in")]


def compare_tools():
    """Per-run dots for both tools: decode speed, time to first token, end-to-end output throughput."""
    metrics = [("decode tok/s (1 / ITL median)", lambda m: m["decode_tps"], 50),
               ("time to first token, median (s)", lambda m: m["ttft_s"], None),
               ("output tok/s (end to end)", lambda m: m["out_tps"], 50)]
    fig, axes = plt.subplots(1, 3, figsize=(10, 3.2))
    for ax, (name, f, target) in zip(axes, metrics):
        for y, (wk, wname) in enumerate(WORKLOADS):
            for k, (tool, label, color) in enumerate(TOOLS):
                rows = [r for r in load(f"base-{tool}-iq2-{wk}-r2") if r["ok"]]
                vals = [f(clean(f"base-{tool}-iq2-{wk}-r2", r["tag"])) for r in rows]
                yy = y + (0.15 if k == 0 else -0.15)
                ax.scatter(vals, [yy] * len(vals), s=44, color=color, edgecolor="white", linewidth=1.5, zorder=3,
                           label=label if y == 0 else None)
        if target:
            ax.axvline(target, color=INK2, lw=1, ls=(0, (3, 3)))
            ax.text(target, len(WORKLOADS) - 0.45, " target 50", color=INK2, fontsize=8, va="bottom")
        ax.set_yticks(range(len(WORKLOADS))); ax.set_yticklabels([w[1] for w in WORKLOADS])
        ax.set_ylim(-0.6, len(WORKLOADS) - 0.3); ax.set_xlim(left=0); ax.grid(axis="y", visible=False)
        ax.set_xlabel(name)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper left", bbox_to_anchor=(0.01, 0.93), ncol=2, frameon=False, fontsize=8.5)
    fig.suptitle("Same UD-IQ2_XS file, 32k context, 256 tokens out, each tool with its own configuration (one dot per run)",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.88))
    fig.savefig(OUT / "tools-baseline.png"); plt.close(fig)


# ------------------------------------------------------------ where prefill and decode time goes (Nsight Systems)
GREY = "#b3b3b3"


def pcie_breakdown():
    rows = [json.loads(l) for l in open("data/pcie-iq2-4k-nsys-r2/phases.jsonl")]
    rows = [r for r in rows if r["phase_name"] == "profiling" and r["wall_s"] > 0.5]     # drop the prompt-cache hit
    arms = [("ub512-mmap", "-ub 512, mmap (default)"), ("ub512-pinned", "-ub 512, pinned host memory"),
            ("ub2048-mmap", "-ub 2048, mmap")]
    mean = lambda xs: sum(xs) / len(xs)
    fig, (ax, bx) = plt.subplots(2, 1, figsize=(8, 4.6), gridspec_kw={"height_ratios": [3, 1.2]})
    for y, (tag, label) in enumerate(reversed(arms)):
        p = [r for r in rows if r["trial"] == tag and r["phase"] == "prefill"]
        k, c, w = mean([r["kernel_and_graph_s"] for r in p]), mean([r["h2d_copy_s"] for r in p]), mean([r["wall_s"] for r in p])
        gb = mean([r["h2d_GB"] for r in p])
        idle = w - mean([r["gpu_busy_s"] for r in p])
        x = 0
        for val, color, name in ((k, BLUE, "GPU kernels"), (c, ORANGE, "host→GPU weight copies"),
                                 (idle, GREY, "GPU idle (host work: staging copies, launches)")):
            ax.barh(y, val, left=x, color=color, height=0.62, edgecolor="white", linewidth=2, label=name if y == 0 else None)
            x += val
        ax.text(x + 0.05, y, f"{w:.2f} s, {gb:.0f} GB copied", va="center", color=INK2, fontsize=8.5)
    ax.set_yticks(range(len(arms))); ax.set_yticklabels([a[1] for a in reversed(arms)])
    ax.set_xlim(0, 4.6); ax.grid(axis="y", visible=False); ax.set_xlabel("prefill of a 4,122-token prompt (s)")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, frameon=False, fontsize=8)
    d = [r for r in rows if r["phase"] == "decode"]
    per_tok = mean([r["wall_s"] for r in d]) / 63 * 1000
    gpu = mean([r["gpu_busy_s"] for r in d]) / 63 * 1000
    bx.barh(0, gpu, color=BLUE, height=0.55, edgecolor="white", linewidth=2)
    bx.barh(0, per_tok - gpu, left=gpu, color=GREY, height=0.55, edgecolor="white", linewidth=2)
    bx.text(gpu / 2, 0, "GPU busy", ha="center", va="center", color="white", fontsize=8.5)
    bx.text(gpu + (per_tok - gpu) / 2, 0, "GPU waits for the CPU", ha="center", va="center", color=INK, fontsize=8.5)
    bx.text(per_tok + 0.4, 0, f"{per_tok:.1f} ms/token", va="center", color=INK2, fontsize=8.5)
    bx.set_yticks([0]); bx.set_yticklabels(["decode, any arm"]); bx.set_xlim(0, per_tok * 1.3)
    bx.grid(axis="y", visible=False); bx.set_xlabel("one decoded token (ms): the CPU computes the experts of 25 layers; no weights cross PCIe")
    fig.suptitle("llama.cpp, UD-IQ2_XS, --n-cpu-moe 25: where the time goes (Nsight Systems, 3 requests per arm)",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / "pcie-breakdown.png"); plt.close(fig)


# ------------------------------------------------------------ llama.cpp MoE cache, and the tuned comparison
def dots(ax, rows, f, target=None):
    """rows: (label, run, arm, color), the arm's trials are tagged <arm>-<repeat> ("" = every trial of the run);
    one dot per run, the median as a bar."""
    for y, (label, run, arm, color) in enumerate(reversed(rows)):
        tags = [r["tag"] for r in load(run) if r["ok"] and (not arm or re.fullmatch(arm + r"-\d+", r["tag"]))]
        vals = [f(clean(run, t)) for t in tags]
        ax.scatter(vals, [y] * len(vals), s=40, color=color, edgecolor="white", linewidth=1.5, zorder=3)
        if vals:
            m = sorted(vals)[len(vals) // 2]
            ax.plot([m, m], [y - 0.28, y + 0.28], color=color, lw=2, zorder=2)
    if target:
        ax.axvline(target, color=INK2, lw=1, ls=(0, (3, 3)))
        ax.text(target, len(rows) - 0.55, " target 50", color=INK2, fontsize=8, va="bottom")
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in reversed(rows)])
    ax.set_ylim(-0.6, len(rows) - 0.3); ax.set_xlim(left=0); ax.grid(axis="y", visible=False)


METRICS = [("decode tok/s (1 / ITL median)", lambda m: m["decode_tps"], 50),
           ("time to first token, median (s)", lambda m: m["ttft_s"], None),
           ("output tok/s (end to end)", lambda m: m["out_tps"], 50)]


def moe_cache():
    R = "moecache-iq2-4k-r2"
    rows = [("--fit on (baseline)", "base-llama-iq2-4k-r2", "", GREY),
            ("ncmoe 25, no cache", R, "n25-nocache", ORANGE),
            ("ncmoe 32, cache 1.9 GB", R, "n32-c1900", ORANGE),
            ("ncmoe 40, cache 2.0 GB", R, "n40-c2000", ORANGE),
            ("ncmoe 40, cache 3.8 GB", R, "n40-c3800", ORANGE),
            ("ncmoe 40, cache 3.8 GB, CPU share 0.25", R, "n40-c3800-cpu25", ORANGE)]
    fig, axes = plt.subplots(1, 3, figsize=(11, 3.4), sharey=True)
    for ax, (name, f, target) in zip(axes, METRICS):
        dots(ax, rows, f, target); ax.set_xlabel(name)
    fig.suptitle("llama.cpp MoE cache, UD-IQ2_XS, 32k context, 4k in / 256 out; tuned arms: -ub 2048, pinned, q8_0 KV, 8 threads",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / "moe-cache.png"); plt.close(fig)


def tools_tuned():
    rows4 = [("llama.cpp, --fit on", "base-llama-iq2-4k-r2", "", GREY),
             ("llama.cpp, tuned + MoE cache", "moecache-iq2-4k-r2", "n40-c3800", ORANGE),
             ("Strata, drafter off", "strata-nodraft-iq2-4k-r2", "", BLUE),
             ("Strata, default (suffix drafter)", "base-strata-iq2-4k-r2", "", BLUE)]
    rows28 = [("llama.cpp, --fit on", "base-llama-iq2-28k-r2", "", GREY),
              ("llama.cpp, tuned + MoE cache", "moecache-iq2-28k-r2", "n40-c3800", ORANGE),
              ("Strata, drafter off", "strata-nodraft-iq2-28k", "", BLUE),
              ("Strata, default (suffix drafter)", "base-strata-iq2-28k-r2", "", BLUE)]
    fig, axes = plt.subplots(2, 3, figsize=(11, 5.2), gridspec_kw={"height_ratios": [4, 4]})
    for j, (name, f, target) in enumerate(METRICS):
        dots(axes[0][j], rows4, f, target); dots(axes[1][j], rows28, f, target)
        axes[1][j].set_xlabel(name)
        if j:
            axes[0][j].set_yticklabels([]); axes[1][j].set_yticklabels([])
    axes[0][0].set_title("4k in / 256 out", loc="left", fontsize=10, color=INK2)
    axes[1][0].set_title("28k in / 256 out", loc="left", fontsize=10, color=INK2)
    fig.suptitle("Same UD-IQ2_XS file, 32k context: llama.cpp before and after tuning, against Strata (one dot per run)",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / "tools-tuned.png"); plt.close(fig)


def nsight_tools():
    """Prefill and decode split into GPU kernels, exposed copies and idle time, llama.cpp tuned against Strata."""
    rows = []
    for f in ("data/moecache-iq2-4k-nsys/phases.jsonl", "data/strata-nsys-iq2-4k/phases.jsonl"):
        rows += [json.loads(l) for l in open(f)]
    rows = [r for r in rows if r["phase_name"] == "profiling"]
    arms = [("n25-nocache", "llama.cpp, ncmoe 25, no cache"), ("n40-c3800", "llama.cpp, ncmoe 40, MoE cache 3.8 GB"),
            ("nodraft", "Strata, drafter off (expert cache 3.5 GB)")]
    mean = lambda xs: sum(xs) / len(xs)
    fig, axes = plt.subplots(1, 2, figsize=(11, 2.9), sharey=True)
    for ax, phase, scale, unit in ((axes[0], "prefill", 1, "s"), (axes[1], "decode", 1000 / 63, "ms")):
        for y, (tag, label) in enumerate(reversed(arms)):
            p = [r for r in rows if r["trial"] == tag and r["phase"] == phase]
            k = mean([r["kernel_and_graph_s"] for r in p]) * scale
            busy = mean([r["gpu_busy_s"] for r in p]) * scale
            w = mean([r["wall_s"] for r in p]) * scale
            cp = mean([r["h2d_copy_s"] for r in p]) * scale
            gb = mean([r["h2d_GB"] for r in p])
            x = 0
            for val, color, name in ((k, BLUE, "GPU kernels"), (busy - k, ORANGE, "host→GPU copies not hidden under kernels"),
                                     (w - busy, GREY, "GPU idle")):
                ax.barh(y, val, left=x, color=color, height=0.62, edgecolor="white", linewidth=2,
                        label=name if (y == 0 and phase == "prefill") else None)
                x += val
            hidden = cp - (busy - k)
            note = f"{w:.2f} {unit}, {gb:.1f} GB in" if phase == "prefill" else f"{w:.1f} {unit}, {gb / 63 * 1000:.0f} MB in"
            if phase == "prefill" and hidden > 0.05:
                note += f", {hidden:.2f} s of copies hidden"
            ax.text(x + 0.03 * (1 if phase == "prefill" else 14), y, note, va="center", color=INK2, fontsize=8)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(arms))); axes[0].set_yticklabels([a[1] for a in reversed(arms)])
    axes[0].set_xlim(0, 3.1); axes[0].set_xlabel("prefill of a 4.1k-token prompt (s)")
    axes[1].set_xlim(0, 36); axes[1].set_xlabel("one decoded token (ms)")
    axes[0].legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, frameon=False, fontsize=8)
    fig.suptitle("Where the time goes, Nsight Systems: llama.cpp tuned (-ub 2048, pinned) against Strata, same file, 4k in / 64 out",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / "nsight-llama-vs-strata.png"); plt.close(fig)


# ------------------------------------------------------------ final matrix (headline data): cold and sustained protocols
FINAL = [("llama-fit", "llama.cpp, --fit on (default)", GREY), ("llama-tuned", "llama.cpp, tuned + MoE cache", ORANGE),
         ("strata-nodraft", "Strata, drafter off", BLUE), ("strata-default", "Strata, default (suffix drafter)", BLUE)]


def final_vals(proto, cfg, wk, f):
    run = f"final-{proto}"
    tags = [r["tag"] for r in load(run) if r["ok"] and re.fullmatch(rf"{cfg}-{wk}-\d+", r["tag"])]
    return [f(clean(run, t)) for t in tags]


def final_dots(ax, configs, wk, f, target=None, sustained=True):
    """One row per configuration: cold runs as filled dots, sustained runs as hollow dots just below, medians as ticks."""
    for y, (cfg, label, color) in enumerate(reversed(configs)):
        for proto, dy, face in (("cold", 0.13, color), ("sustained", -0.13, "white")) if sustained else (("cold", 0, color),):
            vals = final_vals(proto, cfg, wk, f)
            ax.scatter(vals, [y + dy] * len(vals), s=40 if face == "white" else 64, facecolor=face,
                       edgecolor=color if face == "white" else "white", linewidth=1.5 if face == "white" else 1, zorder=3)
            if vals:
                m = sorted(vals)[len(vals) // 2]
                ax.plot([m, m], [y + dy - 0.11, y + dy + 0.11], color=color, lw=2, zorder=2)
    if target:
        ax.axvline(target, color=INK2, lw=1, ls=(0, (3, 3)))
        ax.text(target, len(configs) - 0.55, " target 50", color=INK2, fontsize=8, va="bottom")
    ax.set_yticks(range(len(configs))); ax.set_yticklabels([c[1] for c in reversed(configs)])
    ax.set_ylim(-0.6, len(configs) - 0.3); ax.set_xlim(left=0); ax.grid(axis="y", visible=False)


def final_figure(configs, out, title, sustained=True):
    fig, axes = plt.subplots(2, 3, figsize=(11, 1.2 + 0.62 * 2 * len(configs)))
    for j, (name, f, target) in enumerate(METRICS):
        for i, wk in enumerate(("4k", "28k")):
            final_dots(axes[i][j], configs, wk, f, target, sustained)
            if j:
                axes[i][j].set_yticklabels([])
        axes[1][j].set_xlabel(name)
    axes[0][0].set_title("4k in / 256 out", loc="left", fontsize=10, color=INK2)
    axes[1][0].set_title("28k in / 256 out", loc="left", fontsize=10, color=INK2)
    if sustained:
        from matplotlib.lines import Line2D
        h = [Line2D([], [], ls="", marker="o", ms=7, mfc=INK2, mec="white", label="cold start (GPU at 50 C or less)"),
             Line2D([], [], ls="", marker="o", ms=7, mfc="white", mec=INK2, mew=1.5, label="sustained (back to back)")]
        fig.legend(handles=h, loc="upper left", bbox_to_anchor=(0.01, 0.955), ncol=2, frameon=False, fontsize=8.5)
    fig.suptitle(title, x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.93 if sustained else 0.97))
    fig.savefig(OUT / out); plt.close(fig)


def final_baseline():
    final_figure([FINAL[0], FINAL[2], FINAL[3]], "tools-baseline.png",
                 "Out of the box, same UD-IQ2_XS file, 32k context: 5 cold-start runs per configuration (one dot per run)",
                 sustained=False)


def final_tuned():
    final_figure(FINAL, "tools-tuned.png",
                 "Same UD-IQ2_XS file, 32k context: llama.cpp before and after tuning, against Strata (5 runs per protocol)")


def final_thermal():
    """Decode only, one axis: cold start against sustained, per configuration and workload."""
    rows = [(c, l, col, wk) for wk in ("4k", "28k") for c, l, col in FINAL]
    fig, ax = plt.subplots(figsize=(8.5, 4.6))
    f = lambda m: m["decode_tps"]
    for y, (cfg, label, color, wk) in enumerate(reversed(rows)):
        cold, sus = final_vals("cold", cfg, wk, f), final_vals("sustained", cfg, wk, f)
        med = lambda v: sorted(v)[len(v) // 2]
        if cold and sus:
            ax.plot([med(cold), med(sus)], [y, y], color=GRID, lw=3, zorder=1)
        ax.scatter(cold, [y + 0.12] * len(cold), s=60, facecolor=color, edgecolor="white", linewidth=1, zorder=3)
        ax.scatter(sus, [y - 0.12] * len(sus), s=36, facecolor="white", edgecolor=color, linewidth=1.5, zorder=3)
    ax.set_yticks(range(len(rows))); ax.set_yticklabels([f"{l}, {wk}" for _, l, _, wk in reversed(rows)], fontsize=9)
    ax.axhline(3.5, color=GRID, lw=1)
    ax.set_xlim(left=0); ax.grid(axis="y", visible=False); ax.set_xlabel("decode tok/s (1 / ITL median), one dot per run")
    from matplotlib.lines import Line2D
    h = [Line2D([], [], ls="", marker="o", ms=7, mfc=INK2, mec="white", label="cold start (GPU at 50 C or less)"),
         Line2D([], [], ls="", marker="o", ms=7, mfc="white", mec=INK2, mew=1.5, label="sustained (back to back)")]
    ax.legend(handles=h, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, frameon=False, fontsize=8.5)
    fig.suptitle("Does a warm GPU slow decode? Cold start against sustained runs, same configurations",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    fig.savefig(OUT / "thermal-cold-vs-sustained.png"); plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    search_progress(); prompt_vs_decode(); noise()
    telemetry("phase1-4k", "Baseline, automatic fit, 4k-token prompts")
    telemetry("phase1-28k", "Baseline, automatic fit, 28k-token prompts")
    telemetry("search-botorch-4k", "BoTorch search, 25 trials")
    if Path("data/pcie-iq2-4k-nsys-r2/phases.jsonl").exists():
        pcie_breakdown()
    if all(Path(f"data/base-{t}-iq2-{w}-r2/trials.jsonl").exists() for t, *_ in TOOLS for w, _ in WORKLOADS):
        compare_tools()
        for t, label, _ in TOOLS:
            for w, wname in WORKLOADS:
                telemetry(f"base-{t}-iq2-{w}", f"Baseline, {label}, UD-IQ2_XS, {wname}")
    if Path("data/moecache-iq2-28k-r2/trials.jsonl").exists():
        moe_cache(); tools_tuned()
    if Path("data/final-sustained/trials.jsonl").exists():      # headline data: overrides tools-baseline and tools-tuned
        final_baseline(); final_tuned(); final_thermal()
    if Path("data/strata-nsys-iq2-4k/phases.jsonl").exists():
        nsight_tools()
        telemetry("moecache-iq2-4k", "llama.cpp MoE cache arms, 4k-token prompts")
        telemetry("moecache-iq2-28k", "llama.cpp MoE cache arms, 28k-token prompts")
    print("written:", *sorted(p.name for p in OUT.glob("*.png")))
