#!/bin/bash
# Runs after the two-tool baselines: (1) llama.cpp PCIe test, (2) Strata suffix-drafter A/B.
cd ~/src/llm-tuning
until [ -f runs/baselines-iq2.done ]; do sleep 20; done
cp tune-next.py tune.py
L=runs/after-baselines.log; rm -f runs/after-baselines.done
C="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 64 --requests 3 --warmup 1"
R="run --n-cpu-moe 25 --kv-type q8_0 --threads 8 --threads-batch 8"
# (1a) timings without the profiler
for v in "ub512-mmap --ubatch-log2 9" "ub2048-mmap --ubatch-log2 11" "ub512-mmap-noopoffload --ubatch-log2 9 --no-op-offload" \
         "ub512-pinned --ubatch-log2 9 --load-mode none" "ub2048-pinned --ubatch-log2 11 --load-mode none"; do
  set -- $v; tag=$1; shift
  echo "$(date +%T) pcie $tag" >> $L
  .venv/bin/python tune.py $C --out runs/pcie-iq2-4k $R "$@" --tag $tag >> $L 2>&1
done
# (1b) the same under Nsight Systems
for v in "ub512-mmap --ubatch-log2 9" "ub2048-mmap --ubatch-log2 11" "ub512-pinned --ubatch-log2 9 --load-mode none"; do
  set -- $v; tag=$1; shift
  echo "$(date +%T) nsys $tag" >> $L
  .venv/bin/python tune.py $C --out runs/pcie-iq2-4k-nsys $R "$@" --nsys --tag $tag >> $L 2>&1
done
# (2) Strata: drafter counters and output identity, then the 4k workload with the drafter off (3 restarts)
echo "$(date +%T) strata suffix-draft check" >> $L
.venv/bin/python strata_draft_check.py >> $L 2>&1
echo "$(date +%T) strata 4k, --suffix-draft 0" >> $L
for i in 0 1 2; do
  .venv/bin/python tune.py --backend strata --model iq2 --ctx 32768 --out runs/strata-nodraft-iq2-4k --isl 4096 --osl 256 \
    --requests 8 --warmup 2 run --suffix-draft 0 --tag nodraft-$i >> $L 2>&1
done
echo "$(date +%T) all done" >> $L; touch runs/after-baselines.done
