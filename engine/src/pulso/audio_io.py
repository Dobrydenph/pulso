"""Lectura de audio.

- WAV / AIFF / FLAC: soundfile.
- M4A / AAC / MP3 / MP4 / MOV en macOS: afconvert (del sistema) a WAV temporal. Sin FFmpeg.

OJO encoder delay: cada decodificador recorta el "priming" de MP3/AAC a su manera. Lo que importa es
coincidir con Premiere. El desfase se mide con el golden dataset (mismo tema en WAV y en MP3/AAC)
y se compensa en `ENCODER_OFFSET_S` cuando esté medido. Hasta entonces vale 0.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

log = logging.getLogger(__name__)

COMPRESSED_EXT = {".m4a", ".aac", ".mp3", ".mp4", ".mov", ".m4v", ".caf"}

# Desfase a sumar a los tiempos detectados según el formato, para coincidir con Premiere.
# Se completa con mediciones reales (Etapa 0). Valores en segundos.
ENCODER_OFFSET_S: dict[str, float] = {}


def content_hash(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _afconvert_to_wav(path: Path) -> Path:
    exe = shutil.which("afconvert")
    if exe is None:
        raise RuntimeError(
            f"No puedo leer {path.suffix} sin afconvert (solo macOS). Convertí el archivo a WAV."
        )
    tmp = Path(tempfile.mkdtemp(prefix="pulso_")) / (path.stem + ".wav")
    subprocess.run([exe, "-f", "WAVE", "-d", "LEF32", str(path), str(tmp)],
                   check=True, capture_output=True, timeout=120)
    return tmp


def load_audio(path: str | os.PathLike, mono: bool = True) -> tuple[np.ndarray, int]:
    """Devuelve (señal float32 en [-1, 1], sample_rate). Mono = promedio de canales."""
    p = Path(path)
    src = p
    tmp: Path | None = None
    if p.suffix.lower() in COMPRESSED_EXT:
        if sys.platform == "darwin":
            tmp = src = _afconvert_to_wav(p)
        else:
            raise RuntimeError(f"{p.suffix} solo se soporta en macOS (afconvert). Usá WAV.")
    try:
        y, sr = sf.read(str(src), dtype="float32", always_2d=True)
    finally:
        if tmp is not None:
            shutil.rmtree(tmp.parent, ignore_errors=True)
    y = y.mean(axis=1) if mono else y
    log.debug("cargado %s: %.1f s, %d Hz", p.name, len(y) / sr, sr)
    return np.ascontiguousarray(y), int(sr)


def decoder_info(path: str | os.PathLike) -> dict:
    """Qué herramienta decodificó el archivo (parte de la clave de reproducibilidad)."""
    import platform
    compressed = Path(path).suffix.lower() in COMPRESSED_EXT
    return {"tool": "afconvert" if compressed else f"soundfile {sf.__version__}",
            "os": f"macOS {platform.mac_ver()[0]}" if sys.platform == "darwin" else sys.platform}


def encoder_offset_for(path: str | os.PathLike) -> float:
    return ENCODER_OFFSET_S.get(Path(path).suffix.lower(), 0.0)
