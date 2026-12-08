#!/usr/bin/env python3
"""Per-request prefill/decode breakdown of an Nsight Systems trace of llama-server under AIPerf.

usage: nsys_phases.py <trial dir> ...   (each holds nsys.sqlite and aiperf/profile_export.jsonl)
Prefill = request start -> first token (AIPerf clock, epoch ns), decode = first token -> end of request.
Prints JSON lines: wall time, host->device bytes and copy-engine time, kernel time, time the GPU is busy (union of
kernels and copies), and the host-side time spent in cudaMemcpy*Async calls (staging of pageable memory shows there).
"""
import json, sqlite3, sys
from pathlib import Path


def union(iv):
    tot, cur_s, cur_e = 0, None, None
    for s, e in sorted(iv):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                tot += cur_e - cur_s
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    return tot + ((cur_e - cur_s) if cur_e is not None else 0)


def clip(rows, a, b):
    return [(max(s, a), min(e, b), *rest) for s, e, *rest in rows if e > a and s < b]


def main(d):
    d = Path(d); c = sqlite3.connect(d / "nsys.sqlite")
    cols = [r[1] for r in c.execute("pragma table_info(TARGET_INFO_SESSION_START_TIME)")]
    t0 = c.execute("select utcEpochNs from TARGET_INFO_SESSION_START_TIME").fetchone()[0]
    kinds = dict(c.execute("select id, name from ENUM_CUDA_MEM_KIND"))
    cp = c.execute("select start, end, bytes, srcKind from CUPTI_ACTIVITY_KIND_MEMCPY where copyKind = 1").fetchall()
    dd = c.execute("select start, end, bytes from CUPTI_ACTIVITY_KIND_MEMCPY where copyKind = 8").fetchall()  # device to device (MoE cache -> op-offload copy)
    kn = c.execute("select start, end from CUPTI_ACTIVITY_KIND_KERNEL").fetchall()
    gr = c.execute("select start, end from CUPTI_ACTIVITY_KIND_GRAPH_TRACE").fetchall()   # CUDA graphs (decode)
    api = c.execute("""select r.start, r.end from CUPTI_ACTIVITY_KIND_RUNTIME r join StringIds s on r.nameId = s.id
                       where s.value like 'cudaMemcpy%Async%'""").fetchall()
    reqs = [json.loads(l) for l in open(d / "aiperf/profile_export.jsonl")]
    for r in reqs:
        m = r["metadata"]; s = m["request_start_ns"] - t0
        f = s + int(r["metrics"]["time_to_first_token"]["value"] * 1e6); e = m["request_end_ns"] - t0
        for phase, a, b in (("prefill", s, f), ("decode", f, e)):
            c_ = clip(cp, a, b); k_ = clip(kn, a, b) + clip(gr, a, b); ap = clip(api, a, b)
            src = {}
            for x in c_:
                src[kinds.get(x[3], x[3])] = src.get(kinds.get(x[3], x[3]), 0) + x[2]
            print(json.dumps({"trial": d.name, "phase_name": m["phase_name"], "phase": phase,
                              "wall_s": round((b - a) / 1e9, 3),
                              "h2d_GB": round(sum(x[2] for x in c_) / 1e9, 2),
                              "h2d_copy_s": round(sum(x[1] - x[0] for x in c_) / 1e9, 3),
                              "d2d_GB": round(sum(x[2] for x in clip(dd, a, b)) / 1e9, 2),
                              "h2d_GBps_while_copying": round(sum(x[2] for x in c_) / max(1, sum(x[1] - x[0] for x in c_)), 1),
                              "kernel_and_graph_s": round(sum(x[1] - x[0] for x in k_) / 1e9, 3),
                              "gpu_busy_s": round(union([x[:2] for x in c_] + [x[:2] for x in k_]) / 1e9, 3),
                              "memcpy_api_s": round(sum(x[1] - x[0] for x in ap) / 1e9, 3),
                              "h2d_src_kind_GB": {k: round(v / 1e9, 2) for k, v in src.items()}}))


if __name__ == "__main__":
    for d in sys.argv[1:]:
        main(d)
