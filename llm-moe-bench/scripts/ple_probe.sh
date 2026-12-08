#!/bin/bash
# Start Strata (IQ2_XS 32k profile), one request, then report where the PLE table lives in host memory.
set -u
P=$HOME/src/strata/strata-qwen4-35b-a3b-custom-sc117-abliterated-ud-iq2-xs.json
PLE=$(python3 -c "import json;a=json.load(open('$P'))['args'];print(a[a.index('--ple-gguf')+1])")
echo "PLE file: $PLE ($(stat -c %s "$PLE") bytes)"
python3 -c "import os,sys;fd=os.open(sys.argv[1],os.O_RDONLY);os.posix_fadvise(fd,0,0,os.POSIX_FADV_DONTNEED)" "$PLE"; echo "after evict:"; fincore "$PLE"
free -m | head -2
$HOME/.local/bin/strata serve --profile "$P" --host 127.0.0.1 --port 8790 --offline > /tmp/ple_probe_serve.log 2>&1 &
SP=$!
for i in $(seq 1 180); do curl -sf http://127.0.0.1:8790/v1/models >/dev/null && break; sleep 2; done
echo "ready after ~$((i*2)) s"; echo "PLE at ready:"; fincore "$PLE" | tail -1
curl -s http://127.0.0.1:8790/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"Write a Python function that parses an ISO 8601 date and explain edge cases."}],"max_tokens":128,"temperature":0}' \
  | python3 -c "import json,sys;d=json.load(sys.stdin);print('usage',d.get('usage'))"
desc() { for c in $(pgrep -P $1); do echo $c; desc $c; done; }
DESC=$(desc $SP); echo "children of serve: $DESC"
EP=$(for d in $DESC; do echo "$(awk '/VmRSS/{print $2}' /proc/$d/status 2>/dev/null || echo 0) $d"; done | sort -n | tail -1 | cut -d" " -f2); echo "engine pid $EP $(cat /proc/$EP/comm)"
grep -E "^(VmRSS|RssAnon|RssFile|RssShmem|VmLck|VmPin)" /proc/$EP/status
python3 - "$EP" "$PLE" <<'PY'
import sys,re
pid,ple=sys.argv[1],sys.argv[2]
cur=None; agg={}
for ln in open(f"/proc/{pid}/smaps"):
    m=re.match(r"^[0-9a-f]+-[0-9a-f]+ \S+ \S+ \S+ \S+\s*(.*)$",ln)
    if m: cur=m.group(1).strip() or "[anon]"; continue
    k,_,v=ln.partition(":")
    if k in("Rss","Locked","Size") and cur:
        name=cur if (cur.startswith("/") and cur.endswith(".gguf")) or cur.startswith("[") else ("/dev/nvidia*" if "nvidia" in cur else "other files")
        agg.setdefault(name,{}).setdefault(k,0); agg[name][k]+=int(v.split()[0])
for n,d in sorted(agg.items(),key=lambda x:-x[1].get("Rss",0))[:8]:
    print(f"{d.get('Size',0)/1048576:8.1f} GB mapped {d.get('Rss',0)/1048576:8.1f} GB resident {d.get('Locked',0)/1048576:6.1f} GB locked  {n}")
PY
command -v fincore >/dev/null && fincore "$PLE"
free -m | head -2
grep -iE "ple|pinned|host.*(GB|MiB)|resident" /tmp/ple_probe_serve.log | head -15
kill $SP $DESC 2>/dev/null; sleep 4; for d in $SP $DESC; do ps -p $d >/dev/null && echo "still running $d"; done; echo stopped
