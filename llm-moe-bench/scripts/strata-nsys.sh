#!/bin/bash
# Strata under Nsight Systems, same workload as the llama.cpp Nsight runs; waits for the MoE cache job to finish.
cd ~/src/llm-tuning
until [ -f runs/moecache.done ]; do sleep 20; done
L=runs/strata-nsys.log; rm -f runs/strata-nsys.done
C="--backend strata --model iq2 --ctx 32768 --isl 4096 --osl 64 --requests 3 --warmup 1 --out runs/strata-nsys-iq2-4k"
echo "$(date +%T) nsys strata default" >> $L
.venv/bin/python tune.py $C run --nsys --tag default >> $L 2>&1
echo "$(date +%T) nsys strata nodraft" >> $L
.venv/bin/python tune.py $C run --suffix-draft 0 --nsys --tag nodraft >> $L 2>&1
echo "$(date +%T) all done" >> $L; touch runs/strata-nsys.done
