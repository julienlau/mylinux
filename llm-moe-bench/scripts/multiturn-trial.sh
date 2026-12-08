#!/bin/bash
# First try of multi-turn conversations at 128k (part 2 prep): llama.cpp memory fit, then 4 runs
# (llama.cpp / Strata x MTP off / 3 draft tokens), AIPerf --conversation-turn-mean 4 --isl 16000.
cd ~/src/llm-tuning
while pgrep -f "tune.py" > /dev/null; do sleep 15; done          # never share the GPU with another job
L=runs/mt128-trial.log; rm -f runs/mt128-trial.done
PY=.venv/bin/python
BASE="--model iq2 --ctx 131072"
FIT="--isl 16000 --osl 64 --requests 1 --warmup 1"   # AIPerf rejects a warmup count of 0
L0="--kv-type q8_0 --threads 8 --threads-batch 8 --load-mode none --n-cpu-moe 40"
ENGINES="${ENGINES:-llama strata}"
MT="--isl 16000 --osl 256 --turns 4 --requests 8 --warmup 1"
fit() {  # fit <mtp spec>: largest MoE cache (ub 2048, then 1024) that loads and answers a 16k prompt -> CACHE, UB
  CACHE=0; UB=11
  for ub in 11 10; do
    for c in 2800 2400 2000 1600 1200 800 400 0; do
      echo "$(date +%T) fit mtp $1 ub 2^$ub moe-cache $c" >> $L
      $PY tune.py --backend llama $BASE $FIT --out runs/mt128-fit run $L0 --ubatch-log2 $ub --moe-cache-mib $c --mtp-spec $1 --tag fit-mtp$1-ub$ub-$c >> $L 2>&1
      if tail -1 runs/mt128-fit/trials.jsonl | grep -q '"ok": true'; then CACHE=$c; UB=$ub; return; fi
    done
  done
}
for spec in 0 3; do
  if [[ $ENGINES == *llama* ]]; then
    fit $spec
    echo "$(date +%T) llama mtp $spec: ub 2^$UB, moe cache $CACHE MiB" >> $L
    $PY tune.py --backend llama $BASE $MT --out runs/mt128-trial run $L0 --ubatch-log2 $UB --moe-cache-mib $CACHE --mtp-spec $spec --tag llama-ub$UB-c$CACHE-mtp$spec >> $L 2>&1
  fi
  if [[ $ENGINES == *strata* ]]; then
    echo "$(date +%T) strata mtp $spec" >> $L
    $PY tune.py --backend strata $BASE $MT --out runs/mt128-trial run --mtp-spec $spec --tag strata-mtp$spec >> $L 2>&1
  fi
done
echo "$(date +%T) done" >> $L; touch runs/mt128-trial.done
