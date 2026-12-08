#!/bin/bash
# llama.cpp MoE cache test: 4k and 28k workloads, 3 repeats with the arms interleaved, then two Nsight runs.
cd ~/src/llm-tuning
L=runs/moecache.log; rm -f runs/moecache.done
R="run --kv-type q8_0 --threads 8 --threads-batch 8 --ubatch-log2 11 --load-mode none"
C4="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 256 --requests 8 --warmup 2"
C28="--backend llama --model iq2 --ctx 32768 --isl 28672 --osl 256 --requests 4 --warmup 1"
for i in 0 1 2; do
  for v in "n25-nocache --n-cpu-moe 25" "n40-c3800 --n-cpu-moe 40 --moe-cache-mib 3800" \
           "n40-c2000 --n-cpu-moe 40 --moe-cache-mib 2000" "n32-c1900 --n-cpu-moe 32 --moe-cache-mib 1900" \
           "n40-c3800-cpu25 --n-cpu-moe 40 --moe-cache-mib 3800 --moe-cache-cpu-share 0.25"; do
    set -- $v; tag=$1-$i; shift
    echo "$(date +%T) 4k $tag" >> $L
    .venv/bin/python tune.py $C4 --out runs/moecache-iq2-4k $R "$@" --tag $tag >> $L 2>&1
  done
  for v in "n25-nocache --n-cpu-moe 25" "n40-c3800 --n-cpu-moe 40 --moe-cache-mib 3800"; do
    set -- $v; tag=$1-$i; shift
    echo "$(date +%T) 28k $tag" >> $L
    .venv/bin/python tune.py $C28 --out runs/moecache-iq2-28k $R "$@" --tag $tag >> $L 2>&1
  done
done
CN="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 64 --requests 3 --warmup 1"
for v in "n25-nocache --n-cpu-moe 25" "n40-c3800 --n-cpu-moe 40 --moe-cache-mib 3800"; do
  set -- $v; tag=$1; shift
  echo "$(date +%T) nsys $tag" >> $L
  .venv/bin/python tune.py $CN --out runs/moecache-iq2-4k-nsys $R "$@" --nsys --tag $tag >> $L 2>&1
done
echo "$(date +%T) all done" >> $L; touch runs/moecache.done
