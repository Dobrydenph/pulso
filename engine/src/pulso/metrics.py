"""Métricas del benchmark contra marcas manuales.

Las marcas del golden cubren solo algunos tramos del tema. La precisión (detecciones de más) se cuenta
solo dentro de esos tramos, para no castigar marcadores válidos en partes que no se marcaron.
"""
from __future__ import annotations

import numpy as np

from .analysis import parse_fps


def _nearest(det: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Error con signo (det - ref) del detector más cercano a cada referencia."""
    if len(det) == 0:
        return np.full(len(ref), np.inf)
    j = np.searchsorted(det, ref)
    best = np.full(len(ref), np.inf)
    for jj in (j - 1, j):
        ok = (jj >= 0) & (jj < len(det))
        e = np.full(len(ref), np.inf)
        e[ok] = det[jj[ok]] - ref[ok]
        best = np.where(np.abs(e) < np.abs(best), e, best)
    return best


def labeled_spans(ref: np.ndarray, gap_factor: float = 1.6) -> list[tuple[float, float]]:
    if len(ref) < 2:
        return [(ref[0] - 0.25, ref[0] + 0.25)] if len(ref) else []
    ioi = np.median(np.diff(ref))
    spans, start = [], ref[0]
    for a, b in zip(ref[:-1], ref[1:]):
        if b - a > gap_factor * ioi:
            spans.append((start - ioi / 2, a + ioi / 2))
            start = b
    spans.append((start - ioi / 2, ref[-1] + ioi / 2))
    return spans


def evaluate(det, ref, fps="25", tol_s: float = 0.070) -> dict:
    det = np.sort(np.asarray(det, float))
    ref = np.sort(np.asarray(ref, float))
    frame = float(1 / parse_fps(fps))   # acepta 25, "25", "24000/1001"
    err = _nearest(det, ref)
    within_frame = np.abs(err) <= frame
    hit = np.abs(err) <= tol_s
    spans = labeled_spans(ref)
    in_span = np.zeros(len(det), bool)
    for a, b in spans:
        in_span |= (det >= a) & (det <= b)
    d_in = det[in_span]
    back = np.abs(_nearest(ref, d_in)) <= tol_s if len(d_in) else np.array([], bool)
    e_hit = err[hit]
    miss = np.abs(err[~hit])
    return {
        "n_ref": int(len(ref)),
        "n_det": int(len(d_in)),
        "pct_1fr": 100.0 * within_frame.mean() if len(ref) else float("nan"),
        "recall_70": 100.0 * hit.mean() if len(ref) else float("nan"),
        "precision_70": 100.0 * back.mean() if len(back) else float("nan"),
        "omit": int((~hit).sum()),
        "extra": int((~back).sum()) if len(back) else 0,
        "bias_ms": 1000.0 * float(np.median(e_hit)) if len(e_hit) else float("nan"),
        "jitter_ms": 1000.0 * float(np.median(np.abs(e_hit - np.median(e_hit)))) if len(e_hit) else float("nan"),
        "miss_ms": 1000.0 * float(np.median(miss[np.isfinite(miss)])) if np.isfinite(miss).any() else float("nan"),
    }


def downbeat_accuracy(det_downbeats, ref_downbeats, tol_s: float = 0.070) -> float:
    ref = np.asarray(ref_downbeats, float)
    if len(ref) == 0:
        return float("nan")
    err = _nearest(np.sort(np.asarray(det_downbeats, float)), np.sort(ref))
    return 100.0 * float((np.abs(err) <= tol_s).mean())
