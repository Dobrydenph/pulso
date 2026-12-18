"""Grilla rígida (BPM + fase), fase del compás ("el 1") y frases.

Idea: la electrónica para aftermovies está cuantizada a BPM fijo. En vez de confiar en cada ataque
suelto, se ajusta una grilla a todos los bombos. En breaks la grilla sigue sola y vuelve a coincidir
en el drop. El "1" se busca donde la energía cambia a escala de compás (drops, entradas, cortes).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class GridFit:
    period: float          # segundos por beat
    t0: float              # primer beat de la grilla >= 0
    confidence: float      # 0–1: qué tan bien explica la grilla a los bombos
    n_inliers: int = 0
    residual_ms: float = 0.0

    @property
    def bpm(self) -> float:
        return 60.0 / self.period

    def beats(self, duration: float) -> np.ndarray:
        n = int(np.floor((duration - self.t0) / self.period)) + 1
        return self.t0 + np.arange(max(n, 0)) * self.period


_HIST_CELLS = 2_000_000  # celdas (período × ataque) por bloque en _phase_hist_score


def _phase_hist_score(times: np.ndarray, w: np.ndarray, periods: np.ndarray, bins: int = 64):
    """Para cada período: altura del pico del histograma (ponderado) de fases, y la fase del pico (s).

    Se usa el pico y no la resultante vectorial porque un bajo en contratiempo (fase 0,5) cancelaría
    la resultante del bombo. Con el pico, cada familia de golpes forma su propio pico y gana la más fuerte.
    """
    # Por bloques de períodos: la matriz períodos × ataques entera pesaba ~0,4 GB en un tema de 6 min.
    # Cada bloque usa ~_HIST_CELLS celdas (~16 MB por arreglo), sea cual sea la duración del tema.
    score = np.empty(len(periods))
    peak = np.empty(len(periods), dtype=np.intp)
    step = max(1, _HIST_CELLS // max(len(times), 1))
    for s in range(0, len(periods), step):
        p = periods[s:s + step]
        idx = np.minimum((((times[None, :] / p[:, None]) % 1.0) * bins).astype(np.intp), bins - 1)
        idx += (np.arange(len(p)) * bins)[:, None]             # una fila de `bins` casilleros por período
        H = np.bincount(idx.ravel(), weights=np.broadcast_to(w, idx.shape).ravel(),
                        minlength=len(p) * bins).reshape(len(p), bins)
        Hs = H + 0.5 * (np.roll(H, 1, axis=1) + np.roll(H, -1, axis=1))  # suavizado circular
        k = np.argmax(Hs, axis=1)
        score[s:s + step] = Hs[np.arange(len(p)), k]
        peak[s:s + step] = k
    return score / w.sum(), (peak + 0.5) / bins * periods


def fit_grid(times: np.ndarray, weights: np.ndarray | None = None,
             bpm_range: tuple[float, float] = (88.0, 176.0)) -> GridFit | None:
    """Ajusta BPM y fase a los ataques. bpm_range es semiabierto y de una octava para evitar ×2/÷2."""
    times = np.asarray(times, float)
    if len(times) < 8:
        return None
    w = np.ones_like(times) if weights is None else np.clip(np.asarray(weights, float), 1e-3, None)
    w = w ** 2  # los ataques fuertes (bombo) mandan sobre los débiles (bajo, ruido)

    lo, hi = bpm_range
    # Barrido grueso a 0,02 BPM: suficiente para ubicar el candidato antes del
    # refinamiento fino. Reduce a la mitad el costo del histograma sin cambiar
    # la resolución final de 0,002 BPM.
    bpms = np.arange(lo, hi, 0.02)
    score, _ = _phase_hist_score(times, w, 60.0 / bpms, bins=48)
    b0 = bpms[int(np.argmax(score))]
    bpms = np.arange(b0 - 0.1, b0 + 0.1, 0.002)
    score, phase = _phase_hist_score(times, w, 60.0 / bpms, bins=128)
    k = int(np.argmax(score))
    period, t0 = 60.0 / bpms[k], phase[k]

    # refinamiento por mínimos cuadrados, solo con los ataques que caen cerca de la fase elegida
    for tol_s in (0.08 * period, 0.04 * period, 0.012):
        idx = np.round((times - t0) / period)
        res = times - (t0 + idx * period)
        inl = np.abs(res) < tol_s
        if inl.sum() < 8:
            break
        A = np.stack([np.ones(inl.sum()), idx[inl]], axis=1)
        sol, *_ = np.linalg.lstsq(A, times[inl], rcond=None)
        t0, period = float(sol[0]), float(sol[1])

    idx = np.round((times - t0) / period)
    res = times - (t0 + idx * period)
    inl = np.abs(res) < 0.025
    t0 = t0 % period
    # confianza: ataques explicados por la grilla de corcheas (el bajo en contratiempo es coherente)
    half = period / 2
    res8 = times - (t0 + np.round((times - t0) / half) * half)
    conf = float(w[np.abs(res8) < 0.025].sum() / w.sum())
    resid = float(np.median(np.abs(res[inl])) * 1000) if inl.any() else float("nan")
    return GridFit(period=period, t0=t0, confidence=conf, n_inliers=int(inl.sum()), residual_ms=resid)


def kick_presence(beats: np.ndarray, kicks: np.ndarray, tol: float = 0.030) -> np.ndarray:
    if len(kicks) == 0:
        return np.zeros(len(beats), bool)
    j = np.searchsorted(kicks, beats)
    d = np.full(len(beats), np.inf)
    for jj in (j - 1, j):
        ok = (jj >= 0) & (jj < len(kicks))
        d[ok] = np.minimum(d[ok], np.abs(kicks[jj[ok]] - beats[ok]))
    return d <= tol


def no_kick_regions(beats: np.ndarray, has_kick: np.ndarray, min_beats: int = 8) -> list[tuple[float, float]]:
    out, start = [], None
    for i, hk in enumerate(has_kick):
        if not hk and start is None:
            start = i
        if (hk or i == len(has_kick) - 1) and start is not None:
            end = i if hk else i + 1
            if end - start >= min_beats:
                t_end = beats[end] if end < len(beats) else beats[-1]
                out.append((float(beats[start]), float(t_end)))
            start = None
    return out


def beat_energy(env_t: np.ndarray, env: np.ndarray, beats: np.ndarray, period: float) -> np.ndarray:
    """Energía media de la envolvente en cada beat [t, t+period)."""
    c = np.concatenate([[0.0], np.cumsum(env ** 2)])
    a = np.searchsorted(env_t, beats)
    b = np.searchsorted(env_t, beats + period)
    return (c[b] - c[a]) / np.maximum(b - a, 1)


@dataclass
class Meter:
    beats_per_bar: int = 4
    downbeat_offset: int = 0       # índice (mod beats_per_bar) del primer "1"
    bars_per_phrase: int = 8
    phrase_offset_bars: int = 0
    downbeat_confidence: float = 0.0
    phrase_confidence: float = 0.0
    scores: dict = field(default_factory=dict)


def _offset_by_change(x: np.ndarray, block: int) -> tuple[int, float, np.ndarray]:
    """Busca en qué fase (mod block) caen los cambios estructurales de x.

    x es una señal por beat (o por compás) que es estable dentro de una sección: energía de graves +
    presencia de bombo. El clap en 2 y 4 no está en graves, así que no la ensucia. Las entradas
    (subidas) pesan el doble que las salidas, porque los rellenos suelen cortar el bombo en el 4.
    """
    if len(x) < block + 2:
        return 0, 0.0, np.zeros(block)
    d = np.diff(x, prepend=x[0])
    change = np.maximum(d, 0) + 0.5 * np.maximum(-d, 0)
    i = np.arange(len(x))
    scores = np.array([change[(i % block) == p].sum() for p in range(block)])
    order = np.argsort(scores)[::-1]
    best = int(order[0])
    conf = float(1.0 - scores[order[1]] / (scores[best] + 1e-12))
    return best, conf, scores


def estimate_meter(beats: np.ndarray, period: float, env_t: np.ndarray, env: np.ndarray,
                   has_kick: np.ndarray, beats_per_bar: int = 4, bars_per_phrase: int = 8) -> Meter:
    e = beat_energy(env_t, env, beats, period)
    e = e / (np.percentile(e, 95) + 1e-12)
    signal = np.clip(e, 0, 1.5) + has_kick.astype(float)
    db, dconf, dscores = _offset_by_change(signal, beats_per_bar)

    # frases: misma idea a escala de compases (promedio por compás desde el primer "1")
    nbars = (len(beats) - db) // beats_per_bar
    if nbars >= bars_per_phrase + 2:
        bars = signal[db:db + nbars * beats_per_bar].reshape(nbars, beats_per_bar).mean(axis=1)
        po, pconf, _ = _offset_by_change(bars, bars_per_phrase)
    else:
        po, pconf = 0, 0.0
    return Meter(beats_per_bar, db, bars_per_phrase, po, dconf, pconf, {"downbeat": dscores.tolist()})


def beat_levels(n_beats: int, meter: Meter) -> list[str]:
    out = []
    for i in range(n_beats):
        rel = i - meter.downbeat_offset
        if rel % meter.beats_per_bar != 0:
            out.append("beat")
            continue
        bar = rel // meter.beats_per_bar
        out.append("phrase" if (bar - meter.phrase_offset_bars) % meter.bars_per_phrase == 0 else "downbeat")
    return out
