"""Validación sin marcas: propiedades que la grilla tiene que cumplir sea cual sea la verdad (pruebas metamórficas).

No reemplaza al golden (no dice si el golpe está bien), pero detecta grillas inestables, dependientes del preset
o del volumen, y da evidencia independiente del "1". Sirve para correr sobre muchos temas sin marcar.

Por tema (preset `auto` salvo que se indique):
  presets   todos los presets ponen el golpe en el mismo lugar (con octava: cada beat de la grilla más lenta
            cae sobre uno de la más rápida, ±3 ms)
  shift     con 0,3137 s de silencio al principio, todo se corre exactamente eso (±1 ms)
  gain      a −12 dB, la misma grilla (±1 ms)
  noise     con ruido a −45 dBFS, la misma grilla (±2 ms)
  trim      empezando en 37,21 s, la misma grilla (±2 ms) y los mismos "1"
  aac       re-codificado a AAC (afconvert): la grilla se corre una constante (encoder delay), dispersión ±1 ms
  one       entradas de graves después de ≥ 1 s de silencio que caen en un "1" de Pulso (evidencia del "1")
  attack    arranque del golpe promedio en agudos (> 2 kHz) y medios (150–1000 Hz), en ms respecto de la grilla

Uso: python scripts/validate_unlabeled.py <carpeta o archivos...> [--out validacion.csv] [--jobs 4]
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulso.analysis import PRESETS, analyze_signal  # noqa: E402
from pulso.audio_io import load_audio  # noqa: E402
from pulso.detectors import low_band_envelope  # noqa: E402

AUDIO_EXT = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".aac"}
SHIFT_S, TRIM_S = 0.3137, 37.21


def _grid(a: dict) -> np.ndarray:
    return np.array([b["t"] for b in a["beats"]])


def _ones(a: dict) -> np.ndarray:
    return np.array([b["t"] for b in a["beats"] if b["level"] != "beat"])


def _max_err(a_t: np.ndarray, b_t: np.ndarray, lo: float, hi: float) -> float:
    """Máximo |error| de cada beat de a (en [lo, hi]) al más cercano de b."""
    a_t = a_t[(a_t >= lo) & (a_t <= hi)]
    if len(a_t) == 0 or len(b_t) == 0:
        return float("nan")
    j = np.clip(np.searchsorted(b_t, a_t), 1, len(b_t) - 1)
    return float(np.max(np.minimum(np.abs(b_t[j] - a_t), np.abs(b_t[j - 1] - a_t))))


def _offsets(a_t: np.ndarray, b_t: np.ndarray, lo: float, hi: float) -> np.ndarray:
    a_t = a_t[(a_t >= lo) & (a_t <= hi)]
    j = np.clip(np.searchsorted(b_t, a_t), 1, len(b_t) - 1)
    pick = np.where(np.abs(b_t[j] - a_t) < np.abs(b_t[j - 1] - a_t), b_t[j], b_t[j - 1])
    return pick - a_t


def _band(y, sr, lo, hi):
    from scipy.signal import butter, sosfiltfilt
    kind, wn = ("high", lo) if hi is None else ("band", (lo, hi))
    return sosfiltfilt(butter(4, wn, kind, fs=sr, output="sos"), y)


def _attack_ms(y, sr, beats: np.ndarray, lo, hi) -> float:
    """Arranque (20 % sobre la base) del golpe promedio en una banda, en ms respecto de la grilla."""
    x = _band(y, sr, lo, hi)
    w = np.arange(int(-0.08 * sr), int(0.10 * sr))
    ok = [b for b in beats if int(b * sr) + w[0] > 0 and int(b * sr) + w[-1] < len(x)]
    if len(ok) < 8:
        return float("nan")
    E = np.mean([x[int(b * sr) + w] ** 2 for b in ok], axis=0)
    k = int(0.001 * sr)
    E = np.convolve(E, np.ones(k) / k, "same")
    tt = w / sr * 1000
    # solo cerca del golpe: otros instrumentos (hi-hat del contratiempo, colas) no deben contar como su ataque
    near = (tt >= -30) & (tt <= 40)
    base = np.min(np.convolve(E, np.ones(10 * k) / (10 * k), "same")[(tt >= -40) & (tt <= -5)])
    pk = np.argmax(np.where(near, E, -np.inf))
    if E[pk] < 3 * base:
        return float("nan")      # sin transitorio claro en esa banda
    thr = base + 0.2 * (E[pk] - base)
    i = pk
    while i > 0 and E[i - 1] > thr and tt[i - 1] >= -30:
        i -= 1
    return float(tt[i])


def _silence_entries(y, sr) -> list[float]:
    et, e = low_band_envelope(y, sr, (40, 120))
    on = e > 0.25 * np.percentile(e, 99)
    dt = et[1] - et[0]
    out, quiet = [], 0
    for k in range(len(on)):
        if not on[k]:
            quiet += 1
            continue
        if quiet * dt >= 1.0 and et[k] > 0.05:
            out.append(float(et[k]))
        quiet = 0
    return out


def _aac_roundtrip(y, sr) -> np.ndarray | None:
    if not shutil.which("afconvert"):
        return None
    import wave
    with tempfile.TemporaryDirectory() as d:
        wav, m4a, back = (os.path.join(d, n) for n in ("a.wav", "a.m4a", "b.wav"))
        pcm = (np.clip(y, -1, 1) * 32767).astype("<i2").tobytes()
        with wave.open(wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm)
        r1 = subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", "-b", "256000", wav, m4a], capture_output=True)
        r2 = subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEI16", m4a, back], capture_output=True)
        if r1.returncode or r2.returncode:
            return None
        z, _ = load_audio(back)
        return z


def validate(path: str) -> dict:
    y, sr = load_audio(path)
    name = Path(path).parent.name if Path(path).stem == "audio" else Path(path).name
    row: dict = {"track": name[:48], "dur_s": round(len(y) / sr, 1)}
    a = analyze_signal(y, sr, "auto")
    if not a.get("tempo"):
        row["status"] = "sin grilla"
        return row
    g, dur = _grid(a), len(y) / sr
    row.update(bpm=a["tempo"]["bpm"], conf=a["tempo"]["confidence"], db_conf=a["meter"]["downbeat_confidence"])

    # presets (con octava): cada beat de la grilla más lenta debe caer sobre uno de la más rápida
    worst = 0.0
    for name in PRESETS:
        if name == "auto":
            continue
        b = analyze_signal(y, sr, name)
        if not b.get("tempo"):
            worst = float("inf"); continue
        gb = _grid(b)
        slow, fast = (g, gb) if a["tempo"]["beat_period_s"] >= b["tempo"]["beat_period_s"] else (gb, g)
        worst = max(worst, _max_err(slow, fast, 1.0, dur - 1.0))
    row["presets_ms"] = round(worst * 1000, 1)

    pad = np.zeros(int(round(SHIFT_S * sr)), y.dtype)
    s = analyze_signal(np.concatenate([pad, y]), sr, "auto")
    row["shift_ms"] = round(_max_err(g + len(pad) / sr, _grid(s), 1.0, dur) * 1000, 2)
    row["gain_ms"] = round(_max_err(g, _grid(analyze_signal(y * 10 ** (-12 / 20), sr, "auto")), 1.0, dur - 1) * 1000, 2)
    rng = np.random.default_rng(0)
    n = analyze_signal(y + rng.standard_normal(len(y)).astype(y.dtype) * 10 ** (-45 / 20), sr, "auto")
    row["noise_ms"] = round(_max_err(g, _grid(n), 1.0, dur - 1) * 1000, 2)

    if dur > TRIM_S + 60:
        i = int(TRIM_S * sr)
        t = analyze_signal(y[i:], sr, "auto")
        row["trim_ms"] = round(_max_err(g, _grid(t) + i / sr, TRIM_S + 1, dur - 1) * 1000, 2)
        ones_t = _ones(t) + i / sr
        o = _ones(a); o = o[(o > TRIM_S + 1) & (o < dur - 1)]
        row["trim_one_ok"] = bool(len(o) and _max_err(o, ones_t, 0, dur) < 0.005)

    z = _aac_roundtrip(y, sr)
    if z is not None:
        off = _offsets(g, _grid(analyze_signal(z, sr, "auto")), 1.0, min(dur, len(z) / sr) - 1)
        row["aac_off_ms"] = round(float(np.median(off)) * 1000, 2)
        row["aac_spread_ms"] = round(float(np.max(np.abs(off - np.median(off)))) * 1000, 2)

    ent = _silence_entries(y, sr)
    ones = _ones(a)
    hits = [e for e in ent if len(ones) and np.min(np.abs(ones - e)) < 0.030]
    beats_hit = [e for e in ent if np.min(np.abs(g - e)) < 0.030]
    row["entries"] = len(ent)
    row["entries_on_beat"] = len(beats_hit)
    row["entries_on_one"] = len(hits)

    kb = np.array([b["t"] for b in a["beats"] if b["has_kick"]])
    row["attack_hi_ms"] = _attack_ms(y, sr, kb, 2000, None)
    row["attack_mid_ms"] = _attack_ms(y, sr, kb, 150, 1000)
    row["status"] = "ok"
    return row


CHECKS = [("presets_ms", 3.0), ("shift_ms", 1.0), ("gain_ms", 1.0), ("noise_ms", 2.0), ("trim_ms", 2.0),
          ("aac_spread_ms", 1.5)]


def problems(r: dict) -> list[str]:
    out = [f"{k}={r[k]}" for k, lim in CHECKS if k in r and r[k] == r[k] and r[k] > lim]
    if r.get("trim_one_ok") is False:
        out.append("trim cambia el '1'")
    # entradas fuera de beat: informativo (puede ser un bajo que entra solo en un break), no se cuenta como problema
    # entradas fuera del "1": informativo. Las anacrusas son comunes (golden 03_pine-needle-potion: el bombo entra
    # en el 4 y el "1" de Pulso era correcto), así que no se cuenta como problema.
    for k in ("attack_hi_ms", "attack_mid_ms"):
        v = r.get(k)
        if v is not None and v == v and abs(v) > 5:
            out.append(f"{k}={v:+.1f}")
    return out


def collect(args: list[str]) -> list[str]:
    files = []
    for a in args:
        p = Path(a)
        files += sorted(str(f) for f in p.iterdir() if f.suffix.lower() in AUDIO_EXT) if p.is_dir() else [str(p)]
    # una versión por tema de Epidemic Sound (ES_<id>): la completa si está, si no el primer edit
    by_id: dict[str, str] = {}
    for f in files:
        m = re.match(r"(ES_\d+)", Path(f).name)
        key = m.group(1) if m else f
        if key not in by_id or ("_edit_" in Path(by_id[key]).name and "_edit_" not in Path(f).name):
            by_id[key] = f
    return sorted(by_id.values())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", default="validacion.csv")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = ap.parse_args()
    files = collect(args.inputs)
    with ProcessPoolExecutor(args.jobs) as ex:
        rows = list(ex.map(validate, files))
    keys = sorted({k for r in rows for k in r}, key=lambda k: (k != "track", k))
    with open(args.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader(); w.writerows(rows)
    bad = 0
    for r in rows:
        p = problems(r) if r.get("status") == "ok" else [r.get("status", "?")]
        bad += bool(p)
        print(f"{'✗' if p else '✓'} {r['track']:48s} {r.get('bpm', 0):8.3f} BPM  conf {r.get('conf', 0):.2f}  "
              + ("; ".join(p) if p else ""))
    print(f"\n{len(rows) - bad}/{len(rows)} temas sin problemas. Detalle: {args.out}")


if __name__ == "__main__":
    main()
