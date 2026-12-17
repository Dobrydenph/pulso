"""Detectores de golpes.

Referencias (para el benchmark, usan librosa):
  - full_onsets: ataques sobre todo el espectro.
  - full_beats:  rastreador de pulso genérico (proxy de herramientas tipo BeatEdit).
Propio:
  - kick_attack: ataques de bombo en graves, con refinamiento al inicio físico del golpe
                 (en la banda del click/knock, 200–2500 Hz; si no hay ataque claro, en la señal completa).
El detector final del producto es la grilla de `grid.py`, que usa kick_attack como entrada.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.signal import butter, find_peaks, sosfiltfilt

HOP_S = 0.001  # resolución de las envolventes: 1 ms
ATTACK_BAND = (200.0, 2500.0)  # click + "knock" del bombo: arriba del bajo y del sub, abajo de los hi-hats
ATTACK_MIN_RISE = 0.15         # log10: el ataque en banda tiene que subir ≥ 1,4× sobre los 8 ms previos


# ---------------------------------------------------------------- referencias (librosa)

def full_onsets(y: np.ndarray, sr: int) -> np.ndarray:
    import librosa
    t = librosa.onset.onset_detect(y=y, sr=sr, units="time", backtrack=True)
    return np.unique(np.asarray(t, dtype=float))


def full_beats(y: np.ndarray, sr: int) -> np.ndarray:
    import librosa
    _, t = librosa.beat.beat_track(y=y, sr=sr, units="time")
    return np.unique(np.asarray(t, dtype=float))


# ---------------------------------------------------------------- kick propio

@dataclass
class KickResult:
    times: np.ndarray      # inicio del ataque de cada bombo (s)
    strength: np.ndarray   # fuerza relativa del ataque (peso para la grilla)
    env_t: np.ndarray      # eje temporal de la envolvente de graves
    env: np.ndarray        # envolvente de graves (RMS, lineal)


def _moving_rms(x: np.ndarray, sr: int, win_s: float, hop_s: float = HOP_S) -> tuple[np.ndarray, np.ndarray]:
    """RMS centrado (fase cero) muestreado cada hop_s."""
    win = max(1, int(round(win_s * sr)))
    hop = max(1, int(round(hop_s * sr)))
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    centers = np.arange(0, len(x), hop)
    lo = np.clip(centers - win // 2, 0, len(x))
    hi = np.clip(centers + win // 2 + 1, 0, len(x))
    rms = np.sqrt((c[hi] - c[lo]) / np.maximum(hi - lo, 1))
    return centers / sr, rms


def low_band_envelope(y: np.ndarray, sr: int, band=(40.0, 120.0), win_s: float = 0.010):
    sos = butter(4, band, btype="band", fs=sr, output="sos")
    x = sosfiltfilt(sos, y)  # fase cero: no corre el golpe en el tiempo
    return _moving_rms(x, sr, win_s)


def _refine_attack(y: np.ndarray, sr: int, t_cand: float,
                   before_s: float = 0.045, after_s: float = 0.008) -> float:
    """Busca el inicio físico del ataque cerca del candidato.

    La envolvente de graves llega tarde: el bombo suele arrancar más agudo (~150 Hz) y entra en la banda
    recién cuando su tono baja, y el filtro de fase cero tiene pre-ringing. Por eso el tiempo final se toma
    de la señal completa: la mayor subida de energía (log, ventanas de 2 ms) entre los puntos que llevan
    a un nivel alto. Esa condición evita elegir ruiditos en colas silenciosas.
    """
    a = max(0, int((t_cand - before_s) * sr))
    b = min(len(y), int((t_cand + after_s) * sr))
    if b - a < int(0.006 * sr):
        return t_cand
    t, rms = _moving_rms(y[a:b], sr, 0.002, hop_s=0.0005)
    d = np.diff(np.log10(rms + 1e-7))
    ahead = 6  # 3 ms
    after_level = np.array([rms[i + 1:i + 1 + ahead].max() if i + 1 < len(rms) else 0.0
                            for i in range(len(d))])
    valid = after_level >= 0.5 * rms.max()
    if not valid.any():
        return t_cand
    d = np.where(valid, d, -np.inf)
    return a / sr + t[int(np.argmax(d))]


def _attack_in_band(xb: np.ndarray, sr: int, t_cand: float,
                    before_s: float = 0.080, after_s: float = 0.008, win_s: float = 0.002,
                    hop_s: float = 0.0005) -> float | None:
    """Inicio del ataque buscado en ATTACK_BAND (click + knock del bombo). None si no hay un ataque claro.

    Por qué en banda y no en la señal completa: con un bajo rodante (notas en cada semicorchea) la señal
    completa está llena de graves que oscilan, y la "mayor subida" cae en cualquier ciclo del bajo o en la
    entrada del sub, ~16 ms después del click (golden 01_voices-strlght, tarea 002).

    La ventana mira 80 ms hacia atrás del candidato de graves: si el sub entra tarde y sube lento, el candidato
    aparece hasta ~72 ms después del click (golden 02_fakie-dj-eely con la banda angosta de techno).

    La subida se mide contra el MÁXIMO de los 8 ms previos (no contra el instante anterior): un ataque real
    supera todo lo que sonaba justo antes; una recuperación después de un pozo de nivel, no.
    `xb` es la señal ya filtrada en ATTACK_BAND (fase cero), una sola vez para todo el tema.
    """
    a = max(0, int((t_cand - before_s) * sr))
    b = min(len(xb), int((t_cand + after_s) * sr))
    if b - a < int(0.006 * sr):
        return None
    t, rms = _moving_rms(xb[a:b], sr, win_s, hop_s=hop_s)
    n = len(rms)
    ahead, back = int(round(0.003 / hop_s)), int(round(0.008 / hop_s))
    # after[i] = máx de los 3 ms siguientes; before[i] = máx de los 8 ms previos (rms ≥ 0: rellenar con 0 no cambia el máx)
    after = sliding_window_view(np.concatenate([rms[1:], np.zeros(ahead)]), ahead)[:n - 1].max(axis=1)
    before = sliding_window_view(np.concatenate([np.zeros(back), rms]), back + 1)[:n - 1].max(axis=1)
    valid = after >= 0.5 * rms.max()      # solo subidas que llevan a un nivel alto (no ruiditos)
    if not valid.any():
        return None
    score = np.where(valid, np.log10((after + 1e-7) / (before + 1e-7)), -np.inf)
    k = int(np.argmax(score))
    if score[k] < ATTACK_MIN_RISE:
        return None
    # el RMS centrado de win_s empieza a subir win_s/2 antes del ataque: se compensa
    return a / sr + t[k] + win_s / 2


def kick_attack(y: np.ndarray, sr: int, band=(40.0, 120.0), rel_threshold: float = 0.25,
                level_floor: float = 0.12, min_ioi_s: float = 0.10, refine: bool = True) -> KickResult:
    """Ataques de bombo.

    - rel_threshold: altura mínima de la subida, relativa al percentil 99.5 de subidas.
    - level_floor: nivel mínimo de graves después del ataque, relativo al percentil 99 de la envolvente.
      Evita inventar golpes en intros y breaks sin bombo.
    """
    env_t, env = low_band_envelope(y, sr, band)
    nov = np.maximum(np.diff(env, prepend=env[0]), 0.0)
    ref_nov = np.percentile(nov, 99.5) + 1e-12
    ref_env = np.percentile(env, 99) + 1e-12
    peaks, props = find_peaks(nov, height=rel_threshold * ref_nov,
                              distance=max(1, int(min_ioi_s / HOP_S)))
    look = int(0.030 / HOP_S)
    keep, strength = [], []
    for p, h in zip(peaks, props["peak_heights"]):
        level = env[p:p + look].max() if p < len(env) else 0.0
        if level >= level_floor * ref_env:
            keep.append(p)
            strength.append(h / ref_nov)
    if not keep:
        return KickResult(np.array([]), np.array([]), env_t, env)
    times = env_t[np.array(keep)]
    if refine:
        # primero en la banda del click/knock; si ahí no hay ataque claro (p. ej. un 808 sin click),
        # el método anterior sobre la señal completa
        sos = butter(2, ATTACK_BAND, btype="band", fs=sr, output="sos")
        xb = sosfiltfilt(sos, y)   # después de la envolvente de graves: no sube el pico de memoria
        refined = []
        for t in times:
            tb = _attack_in_band(xb, sr, t)
            refined.append(tb if tb is not None else _refine_attack(y, sr, t))
        times = np.array(refined)
    order = np.argsort(times)
    return KickResult(times[order], np.asarray(strength)[order], env_t, env)
