#!/bin/bash
# sync_runs.sh <run>...: copy trials, per-request AIPerf records and cache stats of gaia runs into data/<run>/
for run in "$@"; do
  mkdir -p data/$run
  scp -q gaia:src/llm-tuning/runs/$run/trials.jsonl data/$run/ 2>/dev/null
  scp -q gaia:src/llm-tuning/runs/$run/results.jsonl data/$run/ 2>/dev/null
  for t in $(ssh gaia "cd src/llm-tuning/runs/$run && ls -d */ 2>/dev/null | tr -d /"); do
    scp -q gaia:src/llm-tuning/runs/$run/$t/aiperf/profile_export.jsonl data/$run/requests-$t.jsonl 2>/dev/null
  done
  ssh gaia "cd src/llm-tuning/runs/$run && grep -H 'MoE cache size\|llama_moe_cache:' */server.log 2>/dev/null" > data/$run/moecache-stats.txt
  ssh gaia "cd src/llm-tuning/runs/$run && grep -H 'expert cache' */server.log 2>/dev/null" > data/$run/expert-cache-stats.txt
  for f in data/$run/moecache-stats.txt data/$run/expert-cache-stats.txt; do [ -s $f ] || rm -f $f; done
  echo "$run: $(ls data/$run | wc -l) files"
done
