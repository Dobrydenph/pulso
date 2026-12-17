"""Benchmark de detectores contra marcas de referencia.

Estructura esperada (ver docs/golden-dataset.md):
  <dataset>/<tema>/audio.(wav|mp3|m4a|aiff|flac)
  <dataset>/<tema>/markers.csv
  <dataset>/<tema>/meta.json   {"fps": 25, "preset": "techno", ...}   (preset: auto si falta)

Detectores:
  full_onsets   ataques en todo el espectro (librosa)
  full_beats    rastreador de pulso genérico (librosa) — proxy de BeatEdit
  kick_attack   ataques de bombo en graves (propio)
  kick_grid     grilla ajustada sobre bombos + fase del compás (propio, el del producto)

Columnas:
  =fr%      marcas con el detector (alineado 'previous') en el MISMO frame — solo con marcas de Premiere (timecode)
  ±1fr%     marcas manuales con un detector a ≤ 1 frame (con timecode: diferencia de frames ≤ 1)
  Rec70%    marcas con un detector a ≤ 70 ms
  Prec70%   detecciones (dentro de los tramos marcados) con una marca a ≤ 70 ms
  Omit      marcas sin detector cerca      Extra  detecciones sin marca cerca
  Bias ms   + tarde / − temprano           Jit ms dispersión (MAD)
            (con timecode, los ms se miden contra el centro del frame marcado)
  Miss ms   distancia mediana de las marcas falladas (300–600 ms = saltó a otro tiempo)
  "1"%      marcas "1"/"F" con un downbeat de la grilla a ≤ 70 ms (solo kick_grid)

Uso: python scripts/benchmark_beats.py ../data/golden [--out benchmark_out] [--no-plots]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import warnings

import numpy as np

warnings.filterwarnings("ignore", message="Mean of empty slice")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulso.analysis import PRESETS, analyze_signal, parse_fps  # noqa: E402
from pulso.audio_io import encoder_offset_for, load_audio  # noqa: E402
from pulso.detectors import full_beats, full_onsets, kick_attack  # noqa: E402
from pulso.markers_io import read_markers  # noqa: E402
from pulso.metrics import downbeat_accuracy, evaluate  # noqa: E402

AUDIO_EXT = (".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".aac")
COLS = ["pct_frame", "pct_1fr", "recall_70", "precision_70", "omit", "extra", "bias_ms", "jitter_ms", "miss_ms"]
ONE_HDR = '"1"%'
HDR = ["=fr%", "±1fr%", "Rec70%", "Prec70%", "Omit", "Extra", "Bias ms", "Jit ms", "Miss ms"]


def find_audio(d: Path) -> Path | None:
    for f in sorted(d.iterdir()):
        if f.suffix.lower() in AUDIO_EXT and not f.name.startswith("."):
            return f
    return None


def run_track(d: Path) -> list[dict]:
    audio = find_audio(d)
    if audio is None or not (d / "markers.csv").exists():
        return []
    meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
    fps = meta.get("fps", 25)
    preset = meta.get("preset", "auto")
    if preset not in PRESETS:
        raise ValueError(f"{d.name}/meta.json: preset desconocido {preset!r} (opciones: {sorted(PRESETS)})")
    markers = read_markers(d / "markers.csv", fps)
    ref = np.array([m.t for m in markers])
    ref_db = np.array([m.t for m in markers if m.label.upper() in ("1", "F")])
    quant = bool(markers) and all(m.frame_quantized for m in markers)
    if quant:   # los "1" también: contra el centro del frame marcado
        ref_db = ref_db + float(1 / parse_fps(fps)) / 2
    y, sr = load_audio(audio)
    off = encoder_offset_for(audio)

    rows = []
    dets = {}
    t = time.time(); dets["full_onsets"] = full_onsets(y, sr); dt_on = time.time() - t
    t = time.time(); dets["full_beats"] = full_beats(y, sr); dt_bt = time.time() - t
    t = time.time(); kr = kick_attack(y, sr, band=PRESETS[preset]["band"]); dets["kick_attack"] = kr.times; dt_k = time.time() - t
    t = time.time(); a = analyze_signal(y, sr, preset); dt_g = time.time() - t
    dets["kick_grid"] = np.array([b["t"] for b in a["beats"]])
    grid_db = np.array([b["t"] for b in a["beats"] if b["level"] != "beat"])
    times = {"full_onsets": dt_on, "full_beats": dt_bt, "kick_attack": dt_k, "kick_grid": dt_g}

    for name, det in dets.items():
        m = evaluate(np.asarray(det) + off, ref, fps=fps, ref_frame_quantized=quant)
        m.update(track=d.name, detector=name, secs=times[name],
                 one_pct=downbeat_accuracy(grid_db + off, ref_db) if name == "kick_grid" else float("nan"))
        rows.append(m)
    return rows, (y, sr, ref, dets, a)


def plot_zoom(out: Path, name: str, y, sr, ref, dets, around: float, span: float = 4.0) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    a, b = max(0.0, around - span / 2), around + span / 2
    i, j = int(a * sr), min(len(y), int(b * sr))
    t = np.arange(i, j) / sr
    fig, axes = plt.subplots(len(dets), 1, figsize=(14, 2.0 * len(dets)), sharex=True)
    for ax, (dn, det) in zip(axes, dets.items()):
        ax.plot(t, y[i:j], lw=0.4, color="0.6")
        for r in ref[(ref >= a) & (ref <= b)]:
            ax.axvline(r, color="tab:green", lw=1.2)
        for x in np.asarray(det)[(np.asarray(det) >= a) & (np.asarray(det) <= b)]:
            ax.axvline(x, color="tab:red", lw=0.9, ls="--")
        ax.set_ylabel(dn, rotation=0, ha="right", fontsize=8)
        ax.set_yticks([])
    axes[0].set_title(f"{name} — verde: marcas manuales · rojo: detector")
    axes[-1].set_xlabel("segundos")
    fig.tight_layout()
    fig.savefig(out / f"{name}_zoom.png", dpi=110)
    plt.close(fig)


def fmt(v) -> str:
    if isinstance(v, (int, np.integer)):
        return f"{v:d}"
    return "—" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.1f}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--out", default="benchmark_out")
    ap.add_argument("--no-plots", action="store_true")
    args = ap.parse_args()
    root, out = Path(args.dataset), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    all_rows = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        res = run_track(d)
        if not res:
            continue
        rows, (y, sr, ref, dets, a) = res
        all_rows += rows
        print(f"\n■ {d.name}   ({a['summary_text'] if a.get('tempo') else 'sin grilla'})")
        print(f"  {'detector':12s} " + " ".join(f"{h:>8s}" for h in HDR) + f" {ONE_HDR:>6s} {'seg':>5s}")
        for r in rows:
            print(f"  {r['detector']:12s} " + " ".join(f"{fmt(r[c]):>8s}" for c in COLS)
                  + f" {fmt(r['one_pct']):>6s} {r['secs']:5.2f}")
        if not args.no_plots and len(ref):
            plot_zoom(out, d.name, y, sr, ref, dets, around=float(ref[min(4, len(ref) - 1)]))

    if not all_rows:
        print("No encontré temas con audio + markers.csv.")
        return
    print("\n■ PROMEDIO")
    for det in ["full_onsets", "full_beats", "kick_attack", "kick_grid"]:
        rs = [r for r in all_rows if r["detector"] == det]
        avg = {c: float(np.nanmean([r[c] for r in rs])) for c in COLS + ["one_pct"]}
        print(f"  {det:12s} " + " ".join(f"{fmt(avg[c]):>8s}" for c in COLS) + f" {fmt(avg['one_pct']):>6s}")

    with open(out / "benchmark.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    print(f"\nResultados en {out}/benchmark.csv" + ("" if args.no_plots else " y gráficos *_zoom.png"))


if __name__ == "__main__":
    main()
