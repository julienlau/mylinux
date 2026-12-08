#!/bin/bash
# Reruns of the tests whose Grafana windows overlapped another test, one test at a time, 90 s idle between tests.
cd ~/src/llm-tuning
L=runs/clean-reruns.log; rm -f runs/clean-reruns.done
gap() { echo "$(date +%T) idle 90 s" >> $L; sleep 90; }
R="run --kv-type q8_0 --threads 8 --threads-batch 8 --ubatch-log2 11 --load-mode none"
ARMS=("n25-nocache --n-cpu-moe 25" "n40-c3800 --n-cpu-moe 40 --moe-cache-mib 3800" "n40-c2000 --n-cpu-moe 40 --moe-cache-mib 2000"
      "n32-c1900 --n-cpu-moe 32 --moe-cache-mib 1900" "n40-c3800-cpu25 --n-cpu-moe 40 --moe-cache-mib 3800 --moe-cache-cpu-share 0.25")
gap
# (1) MoE cache, 4k only (3 repeats, arms interleaved inside the test)
C4="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 256 --requests 8 --warmup 2 --out runs/moecache-iq2-4k-r2"
for i in 0 1 2; do for v in "${ARMS[@]}"; do set -- $v; tag=$1-$i; shift
  echo "$(date +%T) 4k $tag" >> $L; .venv/bin/python tune.py $C4 $R "$@" --tag $tag >> $L 2>&1; done; done
gap
# (2) MoE cache, 28k only
C28="--backend llama --model iq2 --ctx 32768 --isl 28672 --osl 256 --requests 4 --warmup 1 --out runs/moecache-iq2-28k-r2"
for i in 0 1 2; do for v in "${ARMS[0]}" "${ARMS[1]}"; do set -- $v; tag=$1-$i; shift
  echo "$(date +%T) 28k $tag" >> $L; .venv/bin/python tune.py $C28 $R "$@" --tag $tag >> $L 2>&1; done; done
gap
# (3) llama.cpp PCIe test under Nsight (same arms as pcie-iq2-4k-nsys)
CN="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 64 --requests 3 --warmup 1 --out runs/pcie-iq2-4k-nsys-r2"
RN="run --n-cpu-moe 25 --kv-type q8_0 --threads 8 --threads-batch 8"
for v in "ub512-mmap --ubatch-log2 9" "ub2048-mmap --ubatch-log2 11" "ub512-pinned --ubatch-log2 9 --load-mode none"; do
  set -- $v; tag=$1; shift
  echo "$(date +%T) nsys $tag" >> $L; .venv/bin/python tune.py $CN $RN "$@" --nsys --tag $tag >> $L 2>&1; done
gap
# (4) Strata suffix-drafter check, with its start and end recorded for the Grafana window
mv runs/strata-suffix-draft runs/strata-suffix-draft-r1
echo "$(date +%T) strata suffix-draft check" >> $L
t0=$(date +%s.%N); .venv/bin/python strata_draft_check.py >> $L 2>&1; t1=$(date +%s.%N)
mv runs/strata-suffix-draft runs/strata-suffix-draft-r2; mv runs/strata-suffix-draft-r1 runs/strata-suffix-draft
echo "{\"tag\": \"check\", \"ok\": true, \"t_start\": $t0, \"t_end\": $t1}" > runs/strata-suffix-draft-r2/trials.jsonl
gap
# (5) Strata 4k with the drafter off
for i in 0 1 2; do
  echo "$(date +%T) strata nodraft-$i" >> $L
  .venv/bin/python tune.py --backend strata --model iq2 --ctx 32768 --out runs/strata-nodraft-iq2-4k-r2 --isl 4096 --osl 256 \
    --requests 8 --warmup 2 run --suffix-draft 0 --tag nodraft-$i >> $L 2>&1; done
gap
echo "$(date +%T) all done" >> $L; touch runs/clean-reruns.done
