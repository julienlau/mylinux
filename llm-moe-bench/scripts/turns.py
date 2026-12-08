#!/usr/bin/env python3
"""turns.py <run dir>...: per-request table of multi-turn AIPerf runs (conversation, turn, prompt, cache reuse, TTFT, decode)."""
import json, sys
from pathlib import Path


def v(m, k):
    return (m.get(k) or {}).get("value")


for d in sys.argv[1:]:
    f = Path(d) / "aiperf" / "profile_export.jsonl"
    if not f.exists():
        print(f"{d}: no AIPerf records"); continue
    print(f"== {Path(d).name}")
    print(f"{'phase':7} {'conv':>4} {'turn':>4} {'prompt':>7} {'cached':>7} {'new':>6} {'TTFT s':>7} {'new tok/s':>9} {'out':>4} {'decode':>7}")
    for ln in f.read_text().splitlines():
        r = json.loads(ln); md, m = r["metadata"], r.get("metrics", {})
        isl, cached = v(m, "input_sequence_length") or 0, v(m, "usage_prompt_cache_read_tokens") or 0
        ttft, osl, dec = v(m, "time_to_first_token"), v(m, "output_sequence_length") or 0, v(m, "full_decode_duration")
        new = isl - cached
        print(f"{md['benchmark_phase'][:7]:7} {md['conversation_id'][-2:]:>4} {md['turn_index']:>4} {isl:>7} {cached:>7} {new:>6} "
              f"{(ttft or 0)/1000:>7.2f} {new/(ttft/1000) if ttft else 0:>9.0f} {osl:>4} {(osl-1)/(dec/1000) if dec else 0:>7.1f}")
