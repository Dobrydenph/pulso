"""Métricas del benchmark contra marcas manuales.

Las marcas del golden cubren solo algunos tramos del tema. La precisión (detecciones de más) se cuenta
solo dentro de esos tramos, para no castigar marcadores válidos en partes que no se marcaron.
"""
from __future__ import annotations

import numpy as np

from .analysis import parse_fps, snap_to_frame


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


def evaluate(det, ref, fps="25", tol_s: float = 0.070, ref_frame_quantized: bool = False) -> dict:
    """Compara detecciones contra marcas.

    ref_frame_quantized: las marcas vienen de un export de Premiere (timecode), así que cada una es el INICIO
    del frame que contiene el golpe y no el golpe en sí. Entonces:
      - pct_frame / pct_1fr comparan frames: el detector se alinea como el producto (`previous`).
      - las métricas en ms se miden contra el centro del frame (estimador sin sesgo del golpe).
    """
    det = np.sort(np.asarray(det, float))
    ref = np.sort(np.asarray(ref, float))
    fr = parse_fps(fps)                   # acepta 25, "25", "24000/1001"
    frame = float(1 / fr)
    ref_frames = np.round(ref * float(fr)).astype(int) if ref_frame_quantized else None
    if ref_frame_quantized:
        ref = ref + frame / 2
    err = _nearest(det, ref)
    if ref_frame_quantized:
        det_frames = np.array([snap_to_frame(r + e, fr, "previous")[0] if np.isfinite(e) else np.iinfo(int).max // 2
                               for r, e in zip(ref, err)])
        dframe = det_frames - ref_frames
        within_frame = np.abs(dframe) <= 1
        pct_frame = 100.0 * float((dframe == 0).mean()) if len(ref) else float("nan")
    else:
        within_frame = np.abs(err) <= frame
        pct_frame = float("nan")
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
        "pct_frame": pct_frame,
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
