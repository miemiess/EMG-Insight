"""Export the presentation mode (demo/web/present.html) to one PNG per step and a PDF handout.

Every step is opened with ?still (animations in their final state) in headless Edge or Chrome
at 1920x1080. Run from the repository root:

    .venv\\Scripts\\python demo\\web\\export\\present_pdf.py            # all steps -> build/present/
    .venv\\Scripts\\python demo\\web\\export\\present_pdf.py --only 5.1  # a single step

Writes build/present/step_XX.png and build/present/EMGInsight-presentation.pdf (needs Pillow).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
ROOT = WEB.parents[1]
OUT = ROOT / "build" / "present"
BROWSERS = [os.environ.get("REPORT_BROWSER", ""),
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            shutil.which("msedge") or "", shutil.which("chrome") or "", shutil.which("google-chrome") or ""]


def steps() -> list[tuple[int, int]]:
    deck = (WEB / "js" / "present-deck.js").read_text("utf-8")
    counts = [int(n) for n in re.findall(r"register\(\{chapter: \"[^\"]+\", steps: (\d+)", deck)]
    return [(i + 1, k + 1) for i, n in enumerate(counts) for k in range(n)]


def browser() -> str:
    for b in BROWSERS:
        if b and Path(b).exists():
            return b
    raise SystemExit("Edge or Chrome not found; set REPORT_BROWSER")


# scene "How to reproduce a prediction": its last step is shot after Run (real API response replayed)
RUN_AT = {(23, 2)}


def shoot(scene: int, step: int, out: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="present_"))
    run = "&run" if (scene, step) in RUN_AT else ""      # show the finished Run instead of the preset cards
    url = (WEB / "present.html").as_uri() + f"?still{run}#{scene}.{step}"
    try:
        out.unlink(missing_ok=True)
        subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                        f"--user-data-dir={tmp / 'profile'}", "--window-size=1920,1080", "--virtual-time-budget=6000",
                        "--autoplay-policy=no-user-gesture-required", f"--screenshot={out}", url],
                       check=True, capture_output=True, timeout=180)
        end, last = time.time() + 120, -1
        while time.time() < end:       # Edge's launcher returns early; wait for a stable file
            size = out.stat().st_size if out.exists() else -1
            if size > 0 and size == last:
                return out
            last = size
            time.sleep(0.7)
        raise RuntimeError(f"no screenshot for {scene}.{step}")
    finally:
        time.sleep(1.0)
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", help="scene.step, e.g. 5.1")
    ap.add_argument("--jobs", type=int, default=4)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    todo = steps()
    if args.only:
        a, b = (int(v) for v in args.only.split("."))
        todo = [(a, b)]
    names = {st: OUT / f"step_{n + 1:02d}.png" for n, st in enumerate(steps())}
    with ThreadPoolExecutor(args.jobs) as pool:
        for path in pool.map(lambda st: shoot(*st, names[st]), todo):
            print(path.relative_to(ROOT))
    if not args.only:
        from PIL import Image
        pages = [Image.open(names[st]).convert("RGB") for st in todo]
        pdf = OUT / "EMGInsight-presentation.pdf"
        pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=144)
        print(f"{pdf.relative_to(ROOT)} ({len(pages)} pages)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
