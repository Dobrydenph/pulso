"""Genera data/synthetic/<caso>/ con audio.wav, markers.csv (verdad exacta) y meta.json.

En macOS además genera versiones MP3 y AAC con afconvert para medir el encoder delay.
Uso: python scripts/make_synthetic.py [--out ../data/synthetic]
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulso.synth import CASES, render  # noqa: E402


def write_case(c, out: Path) -> None:
    y, sr, tr = render(c)
    d = out / c.name
    d.mkdir(parents=True, exist_ok=True)
    sf.write(d / "audio.wav", y, sr, subtype="PCM_24")
    downs = set(np.round(tr.downbeats, 6))
    phr = set(np.round(tr.phrase_starts, 6))
    with open(d / "markers.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["time_s", "label"])
        for t in tr.kicks:
            r = round(float(t), 6)
            w.writerow([f"{t:.6f}", "F" if r in phr else "1" if r in downs else "b"])
    meta = {"fps": 25, "genre": "synthetic", "bpm": c.bpm, "synthetic": True,
            "no_kick": [[round(a, 4), round(b, 4)] for a, b in tr.no_kick]}
    (d / "meta.json").write_text(json.dumps(meta, indent=2))

    if shutil.which("afconvert"):
        for fmt, ext, args in [("mp3", ".mp3", ["-f", "MPG3", "-d", ".mp3", "-b", "320000"]),
                               ("aac", ".m4a", ["-f", "m4af", "-d", "aac", "-b", "256000"])]:
            dd = out / f"{c.name}__{fmt}"
            dd.mkdir(parents=True, exist_ok=True)
            try:
                subprocess.run(["afconvert", *args, str(d / "audio.wav"), str(dd / f"audio{ext}")],
                               check=True, capture_output=True)
                shutil.copy(d / "markers.csv", dd / "markers.csv")
                shutil.copy(d / "meta.json", dd / "meta.json")
            except subprocess.CalledProcessError as e:
                print(f"  (no pude generar {fmt}: {e.stderr.decode()[:200]})")
                shutil.rmtree(dd, ignore_errors=True)
    print(f"  {c.name}: {len(tr.kicks)} golpes, {len(y) / sr:.1f} s")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "data" / "synthetic"))
    args = ap.parse_args()
    out = Path(args.out)
    print(f"Generando audio sintético en {out}")
    for c in CASES:
        write_case(c, out)


if __name__ == "__main__":
    main()
