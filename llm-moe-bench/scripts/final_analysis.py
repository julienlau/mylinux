#!/usr/bin/env python3
"""Final matrix: per configuration, workload and protocol, the measured metrics and the GPU/CPU state of each run.

usage (from the bench folder): python3 scripts/final_analysis.py [--runs]
Reads data/final-{cold,sustained}/ (trials + per-request records) and data/final-matrix-logs/{gpu,cpu}.csv.
Busy GPU samples = utilization of 50% or more. Throttle reasons are NVML clock event bitmasks (0x4 software power
cap, 0x20 software thermal slowdown, 0x40 hardware thermal slowdown).
"""
import csv, re, sys
from collections import Counter
from datetime import datetime

sys.path.insert(0, "scripts")
import make_figures as m

med = lambda v: sorted(v)[len(v) // 2] if v else float("nan")


def gpu_log():
    out = []
    for r in list(csv.reader(open("data/final-matrix-logs/gpu.csv")))[1:]:
        try:
            t = datetime.strptime(r[0].strip(), "%Y/%m/%d %H:%M:%S.%f").timestamp()
            out.append((t, float(r[1]), float(r[2]), float(r[3]), float(r[5]), int(r[6].strip(), 16)))
        except (ValueError, IndexError):
            pass
    return out


def cpu_log():
    out = []
    for r in list(csv.reader(open("data/final-matrix-logs/cpu.csv")))[1:]:
        try:
            out.append((float(r[0]), float(r[1]), float(r[2])))
        except (ValueError, IndexError):
            pass
    return out


def runs(proto, gpu, cpu):
    rows = []
    for tr in m.load(f"final-{proto}"):
        if not tr["ok"]:
            continue
        cfg, wk, rnd = re.fullmatch(r"(.+)-(4k|28k)-(\d)", tr["tag"]).groups()
        c = m.clean(f"final-{proto}", tr["tag"])
        g = [x for x in gpu if tr["t_start"] <= x[0] <= tr["t_end"]]
        busy = [x for x in g if x[4] >= 50]
        cp = [x for x in cpu if tr["t_start"] <= x[0] <= tr["t_end"]]
        mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")
        rows.append(dict(proto=proto, cfg=cfg, wk=wk, rnd=int(rnd), **c,
                         gpu_start=g[0][1] if g else float("nan"), gpu_busy_c=mean([x[1] for x in busy]),
                         sm_mhz=mean([x[3] for x in busy]), power_w=mean([x[2] for x in busy]),
                         pcap=sum(1 for x in busy if x[5] & 0x4), therm=sum(1 for x in busy if x[5] & 0x60),
                         nbusy=len(busy), cpu_c=mean([x[1] for x in cp]), cpu_mhz=mean([x[2] for x in cp])))
    return rows


if __name__ == "__main__":
    gpu, cpu = gpu_log(), cpu_log()
    allr = runs("cold", gpu, cpu) + runs("sustained", gpu, cpu)
    if "--runs" in sys.argv:
        for r in sorted(allr, key=lambda r: (r["cfg"], r["wk"], r["proto"], r["rnd"])):
            print(f"{r['cfg']:15s} {r['wk']:3s} {r['proto']:9s} r{r['rnd']} start {r['gpu_start']:5.1f}C decode "
                  f"{r['decode_tps']:6.1f} ttft {r['ttft_s']:6.2f} out {r['out_tps']:5.1f} | SM {r['sm_mhz']:5.0f} "
                  f"{r['power_w']:5.1f} W {r['gpu_busy_c']:4.1f}C pcap {r['pcap']}/{r['nbusy']} therm {r['therm']} | "
                  f"CPU {r['cpu_c']:4.1f}C {r['cpu_mhz']:5.0f} MHz")
    print("| Config | Workload | Protocol | n | Decode median [min to max] | TTFT median | Output tok/s median | GPU at start | Mean SM clock | Mean power | CPU pkg |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for cfg, *_ in m.FINAL:
        for wk in ("4k", "28k"):
            for proto in ("cold", "sustained"):
                rs = [r for r in allr if (r["cfg"], r["wk"], r["proto"]) == (cfg, wk, proto)]
                if not rs:
                    continue
                d = [r["decode_tps"] for r in rs]
                g = lambda k, fmt: fmt.format(med([r[k] for r in rs]))
                print(f"| {cfg} | {wk} | {proto} | {len(rs)} | {med(d):.1f} [{min(d):.1f} to {max(d):.1f}] | "
                      f"{g('ttft_s', '{:.2f}')} s | {g('out_tps', '{:.1f}')} | {g('gpu_start', '{:.0f}')} C | "
                      f"{g('sm_mhz', '{:.0f}')} MHz | {g('power_w', '{:.0f}')} W | {g('cpu_c', '{:.0f}')} C |")
