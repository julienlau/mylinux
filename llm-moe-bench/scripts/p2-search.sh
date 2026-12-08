#!/bin/bash
# Part 2: constrained multi-objective Bayesian search (qNEHVI, BoTorch through Optuna) over both engines' settings,
# then a random-search control with the same seed trial. Objectives: follow-up output tok/s (up) and first-turn TTFT
# (down) on the review sessions at 128k; constraint: follow-up TTFT <= 5 s (the prompt cache is reused).
# Engines alternate so that drift and heat spread over both. Budgets: Bayesian 25 (8 Sobol, then qNEHVI), random 15.
cd ~/src/llm-tuning
while pgrep -f "tune.py" > /dev/null; do sleep 15; done          # never share the GPU with another job
L=runs/p2-search.log; rm -f runs/p2-search.done
PY=.venv/bin/python
W="--model iq2 --ctx 131072 --dataset review-sessions.jsonl --requests 12 --warmup 1"
S="search --pareto --seed-trial --followup-ttft-max 5"
nvidia-smi --query-gpu=timestamp,temperature.gpu,power.draw,clocks.sm,utilization.gpu,clocks_event_reasons.active \
  --format=csv,nounits -lms 1000 > runs/p2-search-gpu.csv &
SMI=$!
for job in "strata botorch 25 0" "llama botorch 25 0" "strata random 15 1" "llama random 15 1"; do
  set -- $job
  echo "$(date +%T) $1 $2 budget $3" >> $L
  $PY tune.py --backend $1 $W --out runs/p2-$1-$2 $S --sampler $2 --budget $3 --startup 8 --seed $4 >> $L 2>&1
done
kill $SMI
echo "$(date +%T) done" >> $L; touch runs/p2-search.done
