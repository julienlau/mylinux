#!/bin/bash
# Second batch of reruns, with unique prompts: the two-tool baselines, the no-profiler PCIe arms, Strata 28k drafter off.
# One test at a time, 90 s idle between tests; waits for the first batch.
cd ~/src/llm-tuning
until [ -f runs/clean-reruns.done ]; do sleep 20; done
L=runs/clean-reruns-2.log; rm -f runs/clean-reruns-2.done
gap() { echo "$(date +%T) idle 90 s" >> $L; sleep 90; }
for w in "4k 4096 8 2" "28k 28672 4 1"; do
  set -- $w
  for b in strata llama; do
    echo "$(date +%T) baseline $b-$1" >> $L
    .venv/bin/python tune.py --backend $b --model iq2 --ctx 32768 --out runs/base-$b-iq2-$1-r2 --isl $2 --osl 256 \
      --requests $3 --warmup $4 baseline --repeats 3 >> $L 2>&1
    gap
  done
done
for i in 0 1 2; do
  echo "$(date +%T) strata 28k nodraft-$i" >> $L
  .venv/bin/python tune.py --backend strata --model iq2 --ctx 32768 --out runs/strata-nodraft-iq2-28k --isl 28672 --osl 256 \
    --requests 4 --warmup 1 run --suffix-draft 0 --tag nodraft-$i >> $L 2>&1
done
gap
C="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 64 --requests 3 --warmup 1 --out runs/pcie-iq2-4k-r2"
R="run --n-cpu-moe 25 --kv-type q8_0 --threads 8 --threads-batch 8"
for v in "ub512-mmap --ubatch-log2 9" "ub2048-mmap --ubatch-log2 11" "ub512-mmap-noopoffload --ubatch-log2 9 --no-op-offload" \
         "ub512-pinned --ubatch-log2 9 --load-mode none" "ub2048-pinned --ubatch-log2 11 --load-mode none"; do
  set -- $v; tag=$1; shift
  echo "$(date +%T) pcie $tag" >> $L; .venv/bin/python tune.py $C $R "$@" --tag $tag >> $L 2>&1
done
gap
echo "$(date +%T) all done" >> $L; touch runs/clean-reruns-2.done
