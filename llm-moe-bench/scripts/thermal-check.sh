#!/bin/bash
# Does the GPU's starting temperature change decode speed? Each engine: 3 runs after cooling to <= 50 C, then 3 runs
# back to back. nvidia-smi logs clocks, power, temperature and throttle reasons every 0.5 s. Waits for batch 2.
cd ~/src/llm-tuning
until [ -f runs/clean-reruns-2.done ]; do sleep 20; done
L=runs/thermal-check.log; rm -f runs/thermal-check.done; mkdir -p runs/thermal-check
nvidia-smi --query-gpu=timestamp,temperature.gpu,power.draw,power.limit,clocks.sm,clocks.mem,utilization.gpu,clocks_event_reasons.active \
  --format=csv,nounits -lms 500 > runs/thermal-check/smi.csv &
SMI=$!
cool() { local n=0; while [ "$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits)" -gt 50 ] && [ $n -lt 120 ]; do sleep 5; n=$((n+1)); done
         echo "$(date +%T) cooled to $(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits) C" >> $L; }
S="--backend strata --model iq2 --ctx 32768 --isl 4096 --osl 256 --requests 8 --warmup 2 --out runs/thermal-strata-4k run --suffix-draft 0"
LL="--backend llama --model iq2 --ctx 32768 --isl 4096 --osl 256 --requests 8 --warmup 2 --out runs/thermal-llama-4k run --kv-type q8_0 --threads 8 --threads-batch 8 --ubatch-log2 11 --load-mode none --n-cpu-moe 40 --moe-cache-mib 3800"
for eng in strata llama; do
  [ $eng = strata ] && A=$S || A=$LL
  for i in 0 1 2; do cool; echo "$(date +%T) $eng cold-$i" >> $L; .venv/bin/python tune.py $A --tag cold-$i >> $L 2>&1; done
  for i in 0 1 2; do echo "$(date +%T) $eng hot-$i" >> $L; .venv/bin/python tune.py $A --tag hot-$i >> $L 2>&1; done
  cool
done
kill $SMI
echo "$(date +%T) all done" >> $L; touch runs/thermal-check.done
