#!/bin/bash
# Wait for the baseline runs, set the TTFT constraint from them, then run the BoTorch search (same 4k workload).
cd ~/src/llm-tuning
while pgrep -f "tune.py .*baseline" >/dev/null; do sleep 15; done
TTFT=$(python3 -c '
import json
v=[json.loads(l)["metrics"]["time_to_first_token_p95"] for l in open("runs/phase1-4k/trials.jsonl") if json.loads(l).get("ok")]
print(round(max(v),1) if v else "")')
echo "$(date +%T) baseline TTFT p95 max = ${TTFT} ms" | tee runs/search-botorch-4k.log
ARGS=""; [ -n "$TTFT" ] && ARGS="--ttft-p95-max $TTFT"
.venv/bin/python tune.py --model q2 --ctx 32768 --out runs/search-botorch-4k --isl 4096 --osl 256 --requests 8 --warmup 2 \
  search --sampler botorch --budget 25 --startup 6 --seed 0 $ARGS >> runs/search-botorch-4k.log 2>&1
echo "$(date +%T) search done" >> runs/search-botorch-4k.log
