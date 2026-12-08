#!/usr/bin/env python3
"""Strata's suffix drafter: draft counters and output identity, with it on (run config as written) and off (--suffix-draft 0).

Starts `strata serve` twice on the same run config, sends the same prompts (temperature 0, non-streaming, so the reply
carries `timings`), records draft_n / draft_n_accepted / decode speed and a hash of the text. Run on gaia from ~/src/llm-tuning.
"""
import hashlib, json, subprocess, sys, time, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import tune

OUT = Path("runs/strata-suffix-draft"); OUT.mkdir(parents=True, exist_ok=True)
PROMPTS = {
    "count": "Count from 1 to 120, separated by commas.",
    "code-edit": "Here is a Python function:\n\n" + "\n".join(
        f"def f{i}(x):\n    return x * {i} + {i * 3}\n" for i in range(12)) + "\nRewrite all of it with type hints, changing nothing else.",
    "prose": "Explain in about 200 words how a mixture-of-experts language model routes each token.",
}


def chat(model, text):
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": text}],
                       "max_tokens": 400, "temperature": 0}).encode()
    req = urllib.request.Request(f"http://127.0.0.1:{tune.PORT}/v1/chat/completions", body,
                                 {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=600))


def main():
    tune.MODEL_KEY = "iq2"; tune.BACKEND = "strata"
    rows = []
    for arm, sd in (("drafter-on", None), ("drafter-off", "0")):
        tdir = OUT / arm; tdir.mkdir(exist_ok=True)
        cmd = tune.strata_cmd({"suffix_draft": sd}, False, tdir)
        log = open(tdir / "server.log", "w")
        proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            assert tune.wait_healthy(proc, 600), "strata did not start"
            for name, text in PROMPTS.items():
                for rep in range(2):
                    r = chat(tune.MODEL_NAME, text); t = r.get("timings", {})
                    out = r["choices"][0]["message"]["content"]
                    rows.append({"arm": arm, "prompt": name, "rep": rep, "tokens": t.get("predicted_n"),
                                 "decode_tps": t.get("predicted_per_second"), "draft_n": t.get("draft_n"),
                                 "draft_accepted": t.get("draft_n_accepted"),
                                 "sha": hashlib.sha256(out.encode()).hexdigest()[:12]})
                    (tdir / f"{name}-{rep}.txt").write_text(out)
                    print(json.dumps(rows[-1]), flush=True)
        finally:
            tune.stop(proc)
    (OUT / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    on = {r["prompt"]: r["sha"] for r in rows if r["arm"] == "drafter-on"}
    off = {r["prompt"]: r["sha"] for r in rows if r["arm"] == "drafter-off"}
    print("same text with and without the drafter:", {k: on[k] == off[k] for k in on})


if __name__ == "__main__":
    main()
