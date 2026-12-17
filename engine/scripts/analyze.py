"""Analiza un archivo y escribe el JSON de análisis y (opcional) la pista de click.

Uso:
  python scripts/analyze.py tema.wav --fps 25 --out tema.pulso.json --click tema.click.wav
  python scripts/analyze.py tema.wav --preset techno --density bar
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulso.analysis import PRESETS, analyze_file, filter_density  # noqa: E402
from pulso.click_track import write_click_track  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--preset", default="auto", choices=list(PRESETS))
    ap.add_argument("--fps", default="25")
    ap.add_argument("--align", default="previous", choices=["previous", "nearest", "exact"])
    ap.add_argument("--density", default="bar", choices=["beat", "half", "bar", "phrase"])
    ap.add_argument("--out")
    ap.add_argument("--click")
    args = ap.parse_args()

    a = analyze_file(args.audio, preset=args.preset, fps=args.fps, align=args.align)
    print(a.get("summary_text", ""))
    for w in a.get("warnings", []):
        print("⚠", w)
    marks = filter_density(a, args.density) if a.get("beats") else []
    print(f"{len(marks)} marcadores con densidad '{args.density}' (de {len(a.get('beats', []))} beats)")

    if args.out:
        Path(args.out).write_text(json.dumps(a, indent=1, ensure_ascii=False))
        print(f"JSON: {args.out}")
    if args.click and a.get("beats"):
        write_click_track(args.click, a["beats"], a["source"]["duration_s"])
        print(f"Click: {args.click}")


if __name__ == "__main__":
    main()
