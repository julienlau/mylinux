#!/bin/bash
# Part 2 repeatability check: the seed setting of each engine, 3 times, engines interleaved, on the review sessions
# (128k context, 1 warmup turn + 3 sessions x 4 turns). Decides whether a search trial needs repeats.
cd ~/src/llm-tuning
while pgrep -f "tune.py" > /dev/null; do sleep 15; done          # never share the GPU with another job
L=runs/p2-repeat.log; rm -f runs/p2-repeat.done
PY=.venv/bin/python
W="--model iq2 --ctx 131072 --dataset review-sessions.jsonl --requests 12 --warmup 1"
LL="--kv-type q8_0 --threads 8 --threads-batch 8 --n-cpu-moe 40 --moe-cache-mib 2000 --ubatch-log2 11 --load-mode none"
for r in 1 2 3; do
  echo "$(date +%T) llama $r" >> $L
  $PY tune.py --backend llama $W --out runs/p2-repeat run $LL --tag llama-$r >> $L 2>&1
  echo "$(date +%T) strata $r" >> $L
  $PY tune.py --backend strata $W --out runs/p2-repeat run --expert-cache 2600 --prefill 4096 --tag strata-$r >> $L 2>&1
done
echo "$(date +%T) done" >> $L; touch runs/p2-repeat.done
