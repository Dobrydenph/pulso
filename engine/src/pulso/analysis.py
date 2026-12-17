"""Arma el JSON de análisis (ver docs/contrato-motor.md) y aplica correcciones sin re-analizar."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import secrets
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import ALGORITHM_VERSION, SCHEMA_VERSION
from .audio_io import content_hash, decoder_info, encoder_offset_for, load_audio
from .detectors import kick_attack, low_band_envelope
from .grid import Meter, beat_levels, estimate_meter, fit_grid, kick_presence, no_kick_regions

TICKS_PER_SECOND = 254_016_000_000  # Premiere Pro
PREVIOUS_TOLERANCE_S = 0.0005

PRESETS: dict[str, dict] = {
    "techno":  {"band": (40.0, 110.0), "bpm_range": (100.0, 200.0), "bars_per_phrase": 8},
    "house":   {"band": (40.0, 120.0), "bpm_range": (95.0, 190.0), "bars_per_phrase": 8},
    "melodic": {"band": (40.0, 120.0), "bpm_range": (95.0, 190.0), "bars_per_phrase": 8},
    "hiphop":  {"band": (40.0, 140.0), "bpm_range": (70.0, 140.0), "bars_per_phrase": 4},
    "auto":    {"band": (40.0, 120.0), "bpm_range": (88.0, 176.0), "bars_per_phrase": 8},
}


# ---------------------------------------------------------------- tiempo de Premiere

def parse_fps(fps: str | float | Fraction) -> Fraction:
    """'25', '23.976', '24000/1001', 29.97 → Fraction exacta."""
    if isinstance(fps, Fraction):
        return fps
    s = str(fps).strip()
    known = {"23.976": Fraction(24000, 1001), "23.98": Fraction(24000, 1001),
             "29.97": Fraction(30000, 1001), "59.94": Fraction(60000, 1001)}
    if s in known:
        return known[s]
    return Fraction(s).limit_denominator(1001)


def seconds_to_ticks(t: float) -> int:
    return int(round(t * TICKS_PER_SECOND))


def frame_to_ticks(n: int, fps: Fraction) -> int:
    """Ticks del inicio del frame n, exacto (sin pasar por float). A 29,97 un frame son 8.475.667.200 ticks."""
    return round(Fraction(n) * TICKS_PER_SECOND / fps)


def snap_to_frame(t: float, fps: Fraction, mode: str = "previous") -> tuple[int, float]:
    """Devuelve (número de frame, tiempo en s del frame).

    previous: el frame que contiene el golpe (el corte nunca llega tarde) — por defecto.
              Con tolerancia de 0,5 ms antes del borde del frame siguiente.
    `t` tiene que ser tiempo de SECUENCIA (ya mapeado desde el archivo), no tiempo local del archivo.
    nearest:  el frame más cercano.
    exact:    sin alinear (frame informativo = previous).
    """
    f = t * fps
    if mode in ("previous", "exact"):
        n = math.floor(f + PREVIOUS_TOLERANCE_S * fps)  # un golpe a < 0,5 ms del borde va al frame siguiente
    else:
        n = math.floor(f + 0.5)
    return n, float(n / fps)


# ---------------------------------------------------------------- análisis

def _fmt_time(t: float) -> str:
    m, s = divmod(t, 60)
    return f"{int(m)}:{s:05.2f}"


def _confidence_word(c: float) -> str:
    return "alta" if c >= 0.8 else "media" if c >= 0.5 else "baja"


def analyze_signal(y: np.ndarray, sr: int, preset: str = "auto") -> dict:
    cfg = PRESETS[preset]
    duration = len(y) / sr
    kr = kick_attack(y, sr, band=cfg["band"])
    fit = fit_grid(kr.times, kr.strength, bpm_range=cfg["bpm_range"])
    warnings: list[str] = []
    if fit is None:
        msg = "No encontré suficientes golpes de bombo."
        return {"schema_version": SCHEMA_VERSION, "algorithm_version": ALGORITHM_VERSION, "preset": preset,
                "source": {"sample_rate": sr, "duration_s": duration, "analyzed_range_s": [0.0, duration]},
                "tempo": None, "meter": None, "kick_onsets_s": [round(float(t), 6) for t in kr.times],
                "corrections": [], "beats": [], "regions": [],
                "summary_text": msg, "warnings": [msg]}

    beats = fit.beats(duration)
    hk = kick_presence(beats, kr.times)
    meter = estimate_meter(beats, fit.period, kr.env_t, kr.env, hk,
                           bars_per_phrase=cfg["bars_per_phrase"])
    if meter.downbeat_confidence < 0.25:
        warnings.append("La fase del compás es dudosa: verificá el 1 con 'Set 1 Here'.")
    if fit.confidence < 0.5:
        warnings.append("Pocos golpes coinciden con una grilla fija: puede haber tempo variable.")

    a = {
        "schema_version": SCHEMA_VERSION,
        "algorithm_version": ALGORITHM_VERSION,
        "preset": preset,
        "source": {"sample_rate": sr, "duration_s": duration, "analyzed_range_s": [0.0, duration]},
        "tempo": {"bpm": round(fit.bpm, 4), "beat_period_s": fit.period, "first_beat_s": fit.t0,
                  "confidence": round(fit.confidence, 3), "residual_ms": round(fit.residual_ms, 2)},
        "meter": {"beats_per_bar": meter.beats_per_bar, "downbeat_offset": meter.downbeat_offset,
                  "bars_per_phrase": meter.bars_per_phrase, "phrase_offset_bars": meter.phrase_offset_bars,
                  "downbeat_confidence": round(meter.downbeat_confidence, 3),
                  "phrase_confidence": round(meter.phrase_confidence, 3)},
        "kick_onsets_s": [round(float(t), 6) for t in kr.times],
        "corrections": [],
        "warnings": warnings,
    }
    return rebuild_beats(a)


def analyze_file(path: str, preset: str = "auto", fps: str | None = None, align: str = "previous") -> dict:
    y, sr = load_audio(path)
    a = analyze_signal(y, sr, preset)
    a.setdefault("source", {})
    a["source"].update({"path": str(Path(path).resolve()), "content_hash": content_hash(path),
                        "decoder": decoder_info(path)})
    a["analysis_id"] = secrets.token_hex(6)  # identifica los marcadores de esta corrida: [PULSO 3f9a1c07b2e4]
    off = encoder_offset_for(path)
    key = json.dumps([a["source"]["content_hash"], a["algorithm_version"], preset,
                      PRESETS[preset], a["source"]["decoder"], off], sort_keys=True, default=str)
    a["cache_key"] = "sha256:" + hashlib.sha256(key.encode()).hexdigest()
    if off and a.get("tempo"):
        a["tempo"]["first_beat_s"] += off
        # los bombos se corren igual que la grilla: has_kick y las regiones se recalculan con ellos
        a["kick_onsets_s"] = [round(t + off, 6) for t in a["kick_onsets_s"]]
        a["source"]["encoder_offset_s"] = off
        a = rebuild_beats(a)
    if fps:
        a = with_frames(a, fps, align)
    return a


def rebuild_beats(a: dict) -> dict:
    """Recalcula beats, niveles, presencia de bombo, regiones y resumen desde tempo + meter."""
    t, m = a["tempo"], a["meter"]
    dur = a["source"]["duration_s"]
    period = t["beat_period_s"]
    q = math.floor(t["first_beat_s"] / period)   # si el primer beat se salió de [0, period)
    first = t["first_beat_s"] - q * period
    t["first_beat_s"] = first
    # El beat i de antes es el beat i − q de ahora: los "1" y las frases tienen que quedar en los mismos tiempos.
    # Si downbeat_offset + q cruza un borde de compás, ese compás de más (o de menos) se descuenta de las frases.
    bar_shift = (m["downbeat_offset"] + q) // m["beats_per_bar"]   # // redondea hacia −∞
    m["phrase_offset_bars"] = (m["phrase_offset_bars"] + bar_shift) % m["bars_per_phrase"]
    m["downbeat_offset"] = (m["downbeat_offset"] + q) % m["beats_per_bar"]
    t["bpm"] = round(60.0 / period, 4)
    times = first + np.arange(int(np.floor((dur - first) / period)) + 1) * period
    kicks = np.asarray(a.get("kick_onsets_s", []), float)
    hk = kick_presence(times, kicks)
    meter = Meter(m["beats_per_bar"], m["downbeat_offset"], m["bars_per_phrase"], m["phrase_offset_bars"])
    levels = beat_levels(len(times), meter)
    a["beats"] = [{"i": i, "t": round(float(x), 6), "level": lv, "has_kick": bool(h)}
                  for i, (x, lv, h) in enumerate(zip(times, levels, hk))]
    a["regions"] = [{"type": "no_kick", "start_s": round(s, 3), "end_s": round(e, 3)}
                    for s, e in no_kick_regions(times, hk)]
    first_one = next((b["t"] for b in a["beats"] if b["level"] != "beat" and b["has_kick"]),
                     next((b["t"] for b in a["beats"] if b["level"] != "beat"), first))
    parts = [f"{t['bpm']:.2f} BPM".replace(".", ","),
             f"confianza {_confidence_word(t.get('confidence', 0))}",
             f"primer 1 en {_fmt_time(first_one)}"]
    for r in a["regions"]:
        parts.append(f"sin bombo de {_fmt_time(r['start_s'])} a {_fmt_time(r['end_s'])}")
    a["summary_text"] = " · ".join(parts)
    if "fps" in a:
        a = with_frames(a, a["fps"], a.get("align", "previous"))
    return a


def with_frames(a: dict, fps, align: str = "previous") -> dict:
    fr = parse_fps(fps)
    a["fps"] = f"{fr.numerator}/{fr.denominator}"
    a["align"] = align
    for b in a["beats"]:
        n, tf = snap_to_frame(b["t"], fr, align)
        b["frame"] = n
        b["ticks"] = seconds_to_ticks(b["t"]) if align == "exact" else frame_to_ticks(n, fr)
    return a


def filter_density(a: dict, density: str) -> list[dict]:
    """beat | half | bar | phrase → beats a marcar. No re-analiza."""
    beats = a["beats"]
    if density == "beat":
        return beats
    if density == "half":
        return [b for b in beats if (b["i"] - a["meter"]["downbeat_offset"]) % 2 == 0]
    if density == "bar":
        return [b for b in beats if b["level"] in ("downbeat", "phrase")]
    if density == "phrase":
        return [b for b in beats if b["level"] == "phrase"]
    raise ValueError(density)


# ---------------------------------------------------------------- correcciones

def apply_correction(a: dict, op: str, **kw) -> dict:
    a = copy.deepcopy(a)
    t, m = a["tempo"], a["meter"]
    bpb = m["beats_per_bar"]
    if op == "set_one_here":
        at = float(kw["t"])
        period = t["beat_period_s"]
        k = round((at - t["first_beat_s"]) / period)
        idx = k  # índice del beat elegido en la grilla actual (puede ser negativo)
        m["downbeat_offset"] = idx % bpb
        bar = (idx - m["downbeat_offset"]) // bpb
        m["phrase_offset_bars"] = bar % m["bars_per_phrase"]
    elif op == "shift":
        m["downbeat_offset"] = (m["downbeat_offset"] + int(kw["n"])) % bpb
    elif op == "double":
        # Regla: double y half no mueven los inicios de frase (en segundos).
        # double: cada compás se parte en dos (aparecen "1" nuevos en el medio) y la frase pasa a tener
        # el doble de compases, así dura lo mismo. Sin perder información: half(double(a)) == a.
        bpp = m["bars_per_phrase"]
        d2 = m["downbeat_offset"] * 2            # el beat i de antes es el beat 2i de ahora
        m["downbeat_offset"] = d2 % bpb
        m["phrase_offset_bars"] = (2 * m["phrase_offset_bars"] + d2 // bpb) % (2 * bpp)
        m["bars_per_phrase"] = 2 * bpp
        t["beat_period_s"] /= 2
    elif op == "half":
        # half: la nueva grilla arranca en un inicio de frase, así se conservan las frases y los "1"
        # que caen sobre ellas. Si los compases por frase son pares, la frase pasa a tener la mitad
        # (misma duración en segundos); si son impares, se mantiene y la frase dura el doble.
        start = m["downbeat_offset"] + bpb * m["phrase_offset_bars"]   # índice de un beat de frase
        t["first_beat_s"] += start * t["beat_period_s"]
        t["beat_period_s"] *= 2
        m["downbeat_offset"] = 0
        m["phrase_offset_bars"] = 0
        if m["bars_per_phrase"] % 2 == 0:
            m["bars_per_phrase"] //= 2
    elif op == "nudge":
        t["first_beat_s"] += float(kw["ms"]) / 1000.0
    else:
        raise ValueError(f"operación desconocida: {op}")
    a.setdefault("corrections", []).append({"op": op, **kw})
    return rebuild_beats(a)
