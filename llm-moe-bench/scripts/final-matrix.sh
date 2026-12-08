#!/bin/bash
# Final headline matrix for part 1: 4 configurations x 2 workloads x 5 rounds, under two thermal protocols.
#   cold:      GPU cooled to <= 50 C before every run (integer test: nvidia-smi prints decimals)
#   sustained: runs back to back after one discarded heat-soak run
# Configuration order rotates each round so position and drift spread over all configurations.
# Logs: GPU every 0.5 s (nvidia-smi), CPU package temperature and mean core clock every 1 s.
cd ~/src/llm-tuning
while pgrep -f "tune.py" > /dev/null; do sleep 15; done          # never share the GPU with another job
L=runs/final-matrix.log; rm -f runs/final-matrix.done; mkdir -p runs/final-matrix-logs
nvidia-smi --query-gpu=timestamp,temperature.gpu,power.draw,clocks.sm,clocks.mem,utilization.gpu,clocks_event_reasons.active \
  --format=csv,nounits -lms 500 > runs/final-matrix-logs/gpu.csv &
SMI=$!
HW=$(for d in /sys/class/hwmon/hwmon*; do [ "$(cat $d/name)" = coretemp ] && echo $d; done)
( echo "epoch,cpu_pkg_c,cpu_mhz_mean"; while true; do
    printf "%s,%s,%s\n" "$(date +%s.%N)" "$(( $(cat $HW/temp1_input) / 1000 ))" \
      "$(awk '/cpu MHz/ {s+=$4; n++} END {printf "%.0f", s/n}' /proc/cpuinfo)"; sleep 1; done ) > runs/final-matrix-logs/cpu.csv &
CPULOG=$!
temp() { nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits | cut -d. -f1; }
cool() { local n=0; while [ "$(temp)" -gt 50 ] && [ $n -lt 120 ]; do sleep 5; n=$((n+1)); done
         echo "$(date +%T) cooled to $(temp) C after $((n*5)) s" >> $L; }
W4="--isl 4096 --osl 256 --requests 8 --warmup 2"
W28="--isl 28672 --osl 256 --requests 4 --warmup 1"
TUNED="--kv-type q8_0 --threads 8 --threads-batch 8 --ubatch-log2 11 --load-mode none --n-cpu-moe 40 --moe-cache-mib 3800"
declare -A CFG=(
  [llama-fit]="--backend llama|run --fit"
  [llama-tuned]="--backend llama|run $TUNED"
  [strata-default]="--backend strata|run"
  [strata-nodraft]="--backend strata|run --suffix-draft 0"
)
NAMES=(llama-fit llama-tuned strata-default strata-nodraft)
one() {  # one <protocol> <config> <wk> <round>
  local proto=$1 c=$2 wk=$3 r=$4; local pre=${CFG[$c]%%|*} sub=${CFG[$c]#*|}
  local W=$W4; [ $wk = 28k ] && W=$W28
  echo "$(date +%T) $proto $c-$wk-$r" >> $L
  .venv/bin/python tune.py $pre --model iq2 --ctx 32768 $W --out runs/final-$proto $sub --tag $c-$wk-$r >> $L 2>&1
}
for proto in cold sustained; do
  if [ $proto = sustained ]; then
    echo "$(date +%T) sustained heat-soak (discarded)" >> $L
    .venv/bin/python tune.py --backend strata --model iq2 --ctx 32768 $W4 --out runs/final-heatsoak run --tag soak >> $L 2>&1
  fi
  for r in 0 1 2 3 4; do
    for k in 0 1 2 3; do
      c=${NAMES[$(( (k + r) % 4 ))]}
      for wk in 4k 28k; do [ $proto = cold ] && cool; one $proto $c $wk $r; done
    done
  done
  echo "$(date +%T) $proto done" >> $L
done
kill $SMI $CPULOG
echo "$(date +%T) all done" >> $L; touch runs/final-matrix.done
