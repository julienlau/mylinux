#!/bin/bash
# Download Strata's best-fit build for gaia (Compact + PLE Q8), abliterated, from SC117, then check SHA-256.
set -u
D=~/src/strata-data/models/qwen4-35b-a3b-abliterated
B=https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-Strata/resolve/main
mkdir -p "$D/tokenizer" && cd "$D"
for f in SHA256SUMS.txt README.md Qwen4-35B-A3B-MTP.strata Qwen4-35B-A3B-Loop.safetensors \
         Qwen4-35B-A3B-Compact-abliterated.strata Qwen4-35B-A3B-PLE-Q8_0.gguf; do
  wget -q -c "$B/$f" -O "$f" || echo "FAILED $f"
done
for f in SHA256SUMS.txt chat_template.jinja generation_config.json tiktoken.model tokenizer.json tokenizer_config.json; do
  wget -q -c "$B/tokenizer/$f" -O "tokenizer/$f" || echo "FAILED tokenizer/$f"
done
echo "$(date +%T) downloaded, checking"
grep -E "Compact-abliterated|PLE-Q8_0|MTP.strata|Loop.safetensors" SHA256SUMS.txt | sha256sum -c - 2>&1
(cd tokenizer && sha256sum -c SHA256SUMS.txt 2>&1)
echo "$(date +%T) done"
