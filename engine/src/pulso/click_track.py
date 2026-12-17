"""Pista de click para verificar al oído: se pone debajo del tema en Premiere."""
from __future__ import annotations

import wave

import numpy as np

TONES = {"phrase": (2000.0, 1.0), "downbeat": (1500.0, 0.8), "beat": (1000.0, 0.45)}


def render_clicks(beats: list[dict], duration_s: float, sr: int = 48000, length_s: float = 0.025) -> np.ndarray:
    """Cada click arranca exactamente en el sample del beat (ataque instantáneo)."""
    out = np.zeros(int(np.ceil(duration_s * sr)) + 1, dtype=np.float32)
    n = int(length_s * sr)
    tt = np.arange(n) / sr
    shapes = {lv: (g * np.sin(2 * np.pi * f * tt) * np.exp(-tt / (length_s / 5))).astype(np.float32)
              for lv, (f, g) in TONES.items()}
    for b in beats:
        s = shapes[b["level"]]
        i = int(round(b["t"] * sr))
        if 0 <= i < len(out):
            j = min(len(out), i + n)
            out[i:j] += s[: j - i] * (1.0 if b.get("has_kick", True) else 0.5)
    return np.clip(out, -1, 1)


def write_click_track(path: str, beats: list[dict], duration_s: float, sr: int = 48000) -> str:
    """WAV mono PCM 24 bits con el módulo `wave` de la stdlib (soundfile es solo-dev)."""
    y = render_clicks(beats, duration_s, sr).astype(np.float64)
    pcm = np.round(y * ((1 << 23) - 1)).astype("<i4")
    data = pcm.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()   # little-endian: los 3 bytes bajos
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(3)
        w.setframerate(sr)
        w.writeframes(data)
    return str(path)
