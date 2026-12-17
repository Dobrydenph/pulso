"""Lectura de marcadores exportados desde Premiere.

Acepta:
  1. Export de marcadores de Premiere (columnas tipo "Marker Name", "In", ...; timecode HH:MM:SS:FF
     o HH;MM;SS;FF en drop-frame). Puede venir en UTF-16 y separado por tabs: se detecta solo.
  2. CSV simple: columnas `time_s` y opcional `label`.

Verificá con un export real de tu versión de Premiere y ajustá los nombres de columna si cambian.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .analysis import parse_fps

NAME_COLS = ("marker name", "name", "label", "nombre del marcador", "nombre")
TIME_COLS = ("in", "time_s", "start", "entrada", "inicio")


@dataclass
class Marker:
    t: float
    label: str = ""
    frame_quantized: bool = False   # vino de timecode: `t` es el INICIO del frame que contiene el golpe


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def timecode_to_seconds(tc: str, fps: Fraction) -> float:
    drop = ";" in tc
    parts = [int(p) for p in tc.replace(";", ":").split(":")]
    if len(parts) != 4:
        raise ValueError(f"timecode inválido: {tc}")
    h, m, s, f = parts
    nominal = round(float(fps))
    if drop and nominal in (30, 60):
        d = 2 if nominal == 30 else 4
        total_min = 60 * h + m
        frames = (3600 * h + 60 * m + s) * nominal + f - d * (total_min - total_min // 10)
        return float(frames / fps)
    # non-drop: el timecode cuenta `nominal` frames por "segundo" (también en 23.976)
    frames = (3600 * h + 60 * m + s) * nominal + f
    return float(frames / fps)


def read_markers(path: str | Path, fps="25") -> list[Marker]:
    path = Path(path)
    fr = parse_fps(fps)
    text = _read_text(path)
    header = text.split("\n", 1)[0]   # solo el encabezado: los comentarios pueden tener muchas comas
    delim = "\t" if header.count("\t") > header.count(",") else ","
    rows = list(csv.DictReader(io.StringIO(text), delimiter=delim))
    if not rows:
        return []
    cols = {c.strip().lower(): c for c in rows[0].keys() if c}
    tcol = next((cols[c] for c in TIME_COLS if c in cols), None)
    ncol = next((cols[c] for c in NAME_COLS if c in cols), None)
    if tcol is None:
        raise ValueError(f"No encuentro la columna de tiempo en {path.name}: {list(cols)}")
    out = []
    for r in rows:
        v = (r.get(tcol) or "").strip()
        if not v:
            continue
        tc = ":" in v or ";" in v
        t = timecode_to_seconds(v, fr) if tc else float(v)
        out.append(Marker(t, (r.get(ncol) or "").strip() if ncol else "", frame_quantized=tc))
    out.sort(key=lambda m: m.t)
    return out
