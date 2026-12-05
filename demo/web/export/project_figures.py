"""Copy the report and results figures used by the project explorer (project.html) into demo/web/assets/project/.

Figures are resized to at most 1800 px wide so the page loads offline and on GitHub Pages.
Run from the repository root after the experiments have written their figures:

    .venv\\Scripts\\python demo\\web\\export\\project_figures.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "demo" / "web" / "assets" / "project"

FIGURES = {
    "datasets.jpg": "docs/images/dataset-signals.png",
    "train_gesture.jpg": "docs/figures/train_gesture.png",
    "gesture_confusion.png": "results/gesture/classification/confusion.png",
    "gesture_rejection.png": "results/gesture/classification/rejection_tradeoff.png",
    "gesture_channels.png": "results/gesture/channel_ablation/channel_comparison.png",
    "train_force.jpg": "docs/figures/train_force.png",
    "force_per_user.png": "results/force/regression/per_user_r2.png",
    "force_curves.jpg": "results/force/regression/test_curves.png",
    "force_levels.png": "results/force/levels/confusion.png",
    "force_change.png": "results/force/change/test_changes.png",
    "train_fatigue.jpg": "docs/figures/train_fatigue.png",
    "fatigue_per_subject.png": "results/fatigue/full_dataset/per_subject.png",
    "device_scenes.jpg": "docs/images/device_scenes.jpg",
    "device_gui.jpg": "docs/images/pxPUTs3.png",
    "device_placement.jpg": "hardware/docs/figures/uci-two-channel-placement.png",
    "device_signals.jpg": "results/hardware/s01_signals.png",
    "device_results.jpg": "results/hardware/s01_results.png",
    "device_cohort.jpg": "results/hardware/cohort.png",
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, source in FIGURES.items():
        img = Image.open(ROOT / source)
        if img.width > 1800:
            img = img.resize((1800, round(img.height * 1800 / img.width)), Image.LANCZOS)
        target = OUT / name
        if target.suffix == ".jpg":
            img.convert("RGB").save(target, quality=86, optimize=True)
        else:
            img.save(target, optimize=True)
        print(f"{target.relative_to(ROOT)}  {target.stat().st_size // 1024} KB  <- {source}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
