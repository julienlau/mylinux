#!/usr/bin/env python3
"""Screenshot the two Grafana dashboards for the time window of a run, with headless Chrome (Playwright).

Grafana here has no image-renderer plugin, so the render API cannot be used. The read-only service-account token is
read from $GRAFANA_TOKEN (never stored in this repo) and sent as a request header. The GPU dashboard's datasource UID
and GPU UUID come from $GRAFANA_DS_UID and $GRAFANA_GPU_UUID.

usage (from llm-moe-bench):
  GRAFANA_TOKEN=... <venv-with-playwright>/bin/python scripts/grafana_shots.py <run> [<run> ...]
  <run> is a folder of data/ (its trials.jsonl gives the window), e.g. phase1-4k search-botorch-4k
  <name>=<run>+<run>... captures runs that were interleaved in one job as a single window named <name>
Writes figures/grafana-gpu-<run>.png and figures/grafana-node-<run>.png.
"""
import json, os, sys
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

BASE = "http://localhost:3333"
DASHBOARDS = {
    "gpu": ("/d/vlvPlrgnk/nvidia-gpu-metrics", f"var-datasource={os.environ.get('GRAFANA_DS_UID', '')}&var-job=nvidia_gpu"
            f"&var-node=gaia:9835&var-gpu={os.environ.get('GRAFANA_GPU_UUID', '')}", 1000),
    "node": ("/d/ag6n2vrpmjp4we/node-exporter-single-host", "var-job=node&var-hostname=gaia", 1000),
}
PAD_MS = 60_000
MANIFEST = Path("figures/grafana-windows.json")


def stamp(path, run, t0, t1):
    """Add a band on top of the screenshot naming the run and its time window (the same for both dashboards)."""
    img = Image.open(path).convert("RGB")
    band = 54
    out = Image.new("RGB", (img.width, img.height + band), "white")
    out.paste(img, (0, band))
    d = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        font = ImageFont.load_default()
    f = lambda ms: datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")
    d.text((20, 12), f"{run}   window {f(t0)} -> {f(t1)} (Europe/Paris), same on both dashboards", fill="#191919", font=font)
    out.save(path)


def parts(run):
    return run.split("=", 1)[1].split("+") if "=" in run else [run]


def name(run):
    return run.split("=", 1)[0]


def span(run):
    rows = [json.loads(l) for r in parts(run) for l in open(f"data/{r}/trials.jsonl")]
    return int(min(r["t_start"] for r in rows) * 1000), int(max(r["t_end"] for r in rows) * 1000)


def window(run):
    """The run's span plus up to a minute either side, cut where a neighbouring run starts or ends: gauges and stats
    show the value at the end of the window, so a pad that reaches into the next run would show that run instead."""
    t0, t1 = span(run)
    others = [span(p.parent.name) for p in Path("data").glob("*/trials.jsonl") if p.parent.name not in parts(run)]
    lo = max([t0 - PAD_MS] + [e for s, e in others if e <= t0])
    hi = min([t1 + PAD_MS] + [s for s, e in others if s >= t1])
    return lo, hi


def main(runs):
    token = os.environ["GRAFANA_TOKEN"]
    Path("figures").mkdir(exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=1.5,
                                  extra_http_headers={"Authorization": f"Bearer {token}"})
        page = ctx.new_page()
        for run in runs:
            t0, t1 = window(run)
            for dash, (path, vars_, height) in DASHBOARDS.items():
                page.set_viewport_size({"width": 1600, "height": height})
                url = f"{BASE}{path}?orgId=1&{vars_}&from={t0}&to={t1}&timezone=browser&theme=light&kiosk"
                page.goto(url, wait_until="networkidle", timeout=90_000)
                assert f"from={t0}" in page.url and f"to={t1}" in page.url, page.url   # Grafana kept our window
                page.wait_for_timeout(4000)                     # panels finish drawing after the last query
                # Grafana scrolls inside its own container and draws panels lazily: grow the viewport to the full
                # dashboard height (so rows further down, such as PCIe Throughput, are drawn), then wait again
                full = page.evaluate("""() => Math.max(...[...document.querySelectorAll('*')]
                    .filter(e => e.scrollHeight > e.clientHeight + 10 && getComputedStyle(e).overflowY !== 'visible')
                    .map(e => e.scrollHeight), document.body.scrollHeight)""")
                if full > height:
                    page.set_viewport_size({"width": 1600, "height": full + 40})
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(4000)
                out = f"figures/grafana-{dash}-{name(run)}.png"
                page.screenshot(path=out, full_page=True)
                stamp(out, name(run) + (f" ({' + '.join(parts(run))}, interleaved)" if "=" in run else ""), t0, t1)
                print("wrote", out)
            man = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
            man[name(run)] = {"from_ms": t0, "to_ms": t1, "dashboards": list(DASHBOARDS)}
            MANIFEST.write_text(json.dumps(man, indent=1, sort_keys=True))
        browser.close()


if __name__ == "__main__":
    main(sys.argv[1:])
