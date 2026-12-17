"""Audio sintético con golpes en tiempos exactos (verdad conocida al sample).

Cada caso reproduce una trampa real: clap fuerte en 2 y 4, bajo en contratiempo, intro larga sin bombo,
redoble antes del primer 1, break y drop.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, sosfilt


@dataclass
class Case:
    name: str
    bpm: float
    offset_s: float = 0.25          # silencio antes del primer beat de la grilla
    intro_bars: int = 8              # sin bombo
    main_bars: int = 16
    break_bars: int = 8              # sin bombo
    drop_bars: int = 16
    clap: float = 0.6                # clap en 2 y 4
    hats: float = 0.15
    bass: float = 0.0                # bajo en contratiempo (trampa para el filtro de graves)
    bass_sustain_s: float = 0.12
    pickup_roll: bool = False        # redoble en el último compás de la intro
    kick_style: str = "classic"      # "layered": click + knock agudo y el sub llega ~16 ms después (techno moderno)
    bass_pattern: str = "offbeat"    # "rolling": bajo en las tres semicorcheas que no son el beat
    open_hat: float = 0.0            # hi-hat abierto en el contratiempo (agudos fuertes, cola larga)
    sub_delay_s: float = 0.0165      # solo "layered": cuánto después del click entra el sub
    sr: int = 48000
    seed: int = 1


CASES = [
    Case("house_clap_128", 128.0, clap=0.9),
    Case("techno_offbeat_bass_132", 132.0, bass=0.55, bass_sustain_s=0.18, clap=0.4),
    Case("melodic_long_intro_122", 122.0, intro_bars=16, pickup_roll=True, clap=0.5, hats=0.2),
    Case("techno_rumble_140", 140.0, bass=0.7, bass_sustain_s=0.10, clap=0.3, offset_s=0.613),
    # extended mix de 12 min con BPM decimal justo a mitad del paso grueso viejo (0,05): la deriva
    # acumulada emborronaba el pico y la grilla caía en un alias (109,65 BPM). Ver tarea 001, bloque C.
    Case("extended_decimal_127_925", 127.925, main_bars=168, break_bars=16, drop_bars=192,
         bass=0.55, bass_sustain_s=0.18, clap=0.4),
    # como 01_voices-strlght (golden): bombo con click adelantado al sub, bajo rodante en semicorcheas y
    # hi-hat abierto en el contratiempo. Ahí auto se trababa en el contratiempo y techno llegaba 16 ms tarde.
    Case("techno_rolling_layered_124", 124.0, kick_style="layered", bass_pattern="rolling", bass=1.4,
         bass_sustain_s=0.10, clap=0.0, hats=0.1, open_hat=0.8),
    # como 02_fakie-dj-eely (golden): en el tema real el sub sube lento y el candidato de graves aparece hasta
    # +72 ms después del click, fuera de la ventana de búsqueda (45 ms). Acá se reproduce esa distancia con un
    # sub que entra 70 ms después (en el sintético el candidato cae justo donde entra el sub).
    Case("delayed_sub_138", 138.0, kick_style="layered", sub_delay_s=0.070, clap=0.5, hats=0.15),
]


def _env(n, sr, attack_s, decay_s):
    t = np.arange(n) / sr
    return (1 - np.exp(-t / max(attack_s, 1e-5))) * np.exp(-t / decay_s)


def kick_layered(sr, sub_delay_s=0.0165):
    """Bombo en capas: click agudo + knock (400→150 Hz) en t=0, y el sub (55 Hz) entra sub_delay_s después."""
    n = int(0.35 * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(11)
    click = rng.standard_normal(n) * np.exp(-t / 0.0015) * 0.6
    f = 150 + 250 * np.exp(-t / 0.006)
    knock = np.sin(2 * np.pi * np.cumsum(f) / sr) * _env(n, sr, 0.0003, 0.012) * 0.5
    d = int(sub_delay_s * sr)
    ts = np.arange(n - d) / sr
    body = np.zeros(n)
    body[d:] = np.sin(2 * np.pi * 55 * ts) * _env(n - d, sr, 0.004, 0.10) * 1.2
    return click + knock + body


def kick(sr):
    n = int(0.35 * sr)
    t = np.arange(n) / sr
    f = 45 + 105 * np.exp(-t / 0.03)
    body = np.sin(2 * np.pi * np.cumsum(f) / sr) * _env(n, sr, 0.0008, 0.12)
    rng = np.random.default_rng(7)
    click = rng.standard_normal(n) * np.exp(-t / 0.002) * 0.25
    return body + click


def noise_hit(sr, dur, band, decay, seed):
    n = int(dur * sr)
    rng = np.random.default_rng(seed)
    sos = butter(2, band, btype="band", fs=sr, output="sos")
    return sosfilt(sos, rng.standard_normal(n)) * _env(n, sr, 0.0005, decay) * 3


def bass_note(sr, sustain, freq=52.0):
    n = int((sustain + 0.1) * sr)
    t = np.arange(n) / sr
    e = (1 - np.exp(-t / 0.004)) * np.where(t < sustain, 1.0, np.exp(-(t - sustain) / 0.03))
    return np.sin(2 * np.pi * freq * t) * e


@dataclass
class Truth:
    beats: np.ndarray        # toda la grilla
    kicks: np.ndarray        # beats con bombo (tiempo exacto del ataque)
    downbeats: np.ndarray    # "1" de cada compás (toda la grilla)
    phrase_starts: np.ndarray
    no_kick: list = field(default_factory=list)


def render(c: Case) -> tuple[np.ndarray, int, Truth]:
    sr, period = c.sr, 60.0 / c.bpm
    sections = [("intro", c.intro_bars, False), ("main", c.main_bars, True),
                ("break", c.break_bars, False), ("drop", c.drop_bars, True)]
    total_bars = sum(s[1] for s in sections)
    n_beats = total_bars * 4
    dur = c.offset_s + n_beats * period + 1.0
    y = np.zeros(int(dur * sr) + sr)

    def add(sig, t, gain=1.0):
        i = int(round(t * sr))
        j = min(len(y), i + len(sig))
        y[i:j] += gain * sig[: j - i]

    K = kick_layered(sr, c.sub_delay_s) if c.kick_style == "layered" else kick(sr)
    ohat_s = noise_hit(sr, 0.20, (5000, 15000), 0.06, 9)
    clap_s = noise_hit(sr, 0.15, (900, 4000), 0.05, 3)
    hat_s = noise_hit(sr, 0.05, (6000, 14000), 0.012, 5)
    B = bass_note(sr, c.bass_sustain_s)

    beats = c.offset_s + np.arange(n_beats) * period
    kicks, no_kick, phrase_starts = [], [], []
    bar = 0
    for name, nbars, has_kick in sections:
        phrase_starts.append(beats[bar * 4])
        if not has_kick:
            no_kick.append((beats[bar * 4], beats[min((bar + nbars) * 4, n_beats - 1)]))
        for b in range(bar, bar + nbars):
            for q in range(4):
                t = beats[b * 4 + q]
                if has_kick:
                    add(K, t)
                    kicks.append(t)
                    if c.bass:
                        steps = (0.25, 0.5, 0.75) if c.bass_pattern == "rolling" else (0.5,)
                        for st in steps:
                            add(B, t + st * period, c.bass)
                    if c.open_hat:
                        add(ohat_s, t + period / 2, c.open_hat)
                if q in (1, 3) and (has_kick or name == "break"):
                    add(clap_s, t, c.clap)
                add(hat_s, t + period / 2, c.hats)
                if has_kick:
                    add(hat_s, t, c.hats * 0.6)
        bar += nbars

    if c.pickup_roll:  # redoble en semicorcheas, creciendo, en el último compás de la intro
        start = beats[(c.intro_bars - 1) * 4]
        for k in range(16):
            add(clap_s, start + k * period / 4, 0.2 + 0.6 * k / 15)

    # pad armónico que entra y sale con las secciones (energía no percusiva)
    t = np.arange(len(y)) / sr
    pad = sum(np.sin(2 * np.pi * f * t) for f in (220.0, 277.2, 329.6)) * 0.04
    y += pad * np.clip(t / 4.0, 0, 1)

    y = y / (np.abs(y).max() + 1e-9) * 0.9
    truth = Truth(beats=beats, kicks=np.array(kicks), downbeats=beats[::4],
                  phrase_starts=np.array(phrase_starts), no_kick=no_kick)
    return y.astype(np.float32), sr, truth
