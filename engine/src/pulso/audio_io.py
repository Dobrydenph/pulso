"""Lectura de audio.

- WAV (PCM 8/16/24/32 bits, float 32/64, WAVE_FORMAT_EXTENSIBLE): lector propio, sin dependencias.
- Todo lo demás (AIFF, FLAC, M4A, AAC, MP3, MP4, MOV, CAF) y los WAV con códecs: afconvert del sistema
  (macOS, usa AudioToolbox) a WAV float temporal. Sin FFmpeg ni libsndfile (LGPL, solo-dev).
  Las muestras son idénticas bit a bit a las de soundfile (test_load_audio_matches_soundfile).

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

log = logging.getLogger(__name__)

COMPRESSED_EXT = {".m4a", ".aac", ".mp3", ".mp4", ".mov", ".m4v", ".caf"}
WAV_EXT = {".wav", ".wave"}
WAV_READER = "pulso-wav 1"     # cambia si cambia cómo se leen los WAV (entra en la clave de reproducibilidad)

_PCM, _FLOAT, _EXTENSIBLE = 0x0001, 0x0003, 0xFFFE


class UnsupportedWav(ValueError):
    """WAV que el lector propio no maneja (códec comprimido, por ejemplo): se decodifica con afconvert."""


def read_wav(path: str | os.PathLike) -> tuple[np.ndarray, int]:
    """WAV → (float32 [n, canales], sr). Escala como libsndfile: entero / 2^(bits−1); 8 bits sin signo."""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise UnsupportedWav(f"{Path(path).name}: no es un WAV RIFF")
    pos, fmt, body = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], int.from_bytes(data[pos + 4:pos + 8], "little")
        start = pos + 8
        if cid == b"fmt ":
            fmt = data[start:start + size]
        elif cid == b"data":
            # tamaño 0 o 0xFFFFFFFF (grabadores interrumpidos, > 4 GB): hasta el final del archivo
            end = len(data) if size in (0, 0xFFFFFFFF) or start + size > len(data) else start + size
            body = memoryview(data)[start:end]
            if fmt is not None:
                break
        pos = start + size + (size & 1)
    if fmt is None or body is None or len(fmt) < 16:
        raise UnsupportedWav(f"{Path(path).name}: WAV sin bloques fmt/data")
    tag = int.from_bytes(fmt[0:2], "little")
    ch = int.from_bytes(fmt[2:4], "little")
    sr = int.from_bytes(fmt[4:8], "little")
    bits = int.from_bytes(fmt[14:16], "little")
    if tag == _EXTENSIBLE and len(fmt) >= 26:
        tag = int.from_bytes(fmt[24:26], "little")      # primeros 2 bytes del GUID del subformato
    width = bits // 8
    if ch < 1 or sr < 1 or bits % 8 or width < 1:
        raise UnsupportedWav(f"{Path(path).name}: formato inválido")
    n = len(body) // (width * ch)
    raw = np.frombuffer(body[:n * width * ch], dtype=np.uint8)
    if tag == _FLOAT and bits in (32, 64):
        y = raw.view("<f4" if bits == 32 else "<f8").astype(np.float32)
    elif tag == _PCM and bits == 8:
        y = (raw.astype(np.float32) - 128.0) / 128.0
    elif tag == _PCM and bits in (16, 32):
        y = raw.view("<i2" if bits == 16 else "<i4").astype(np.float32) / np.float32(2.0 ** (bits - 1))
    elif tag == _PCM and bits == 24:
        b = raw.reshape(-1, 3).astype(np.int32)
        v = (b[:, 0] << 8) | (b[:, 1] << 16) | (b[:, 2] << 24)        # a int32 con signo, como libsndfile
        y = v.astype(np.float32) / np.float32(2.0 ** 31)
    else:
        raise UnsupportedWav(f"{Path(path).name}: WAV con formato {tag:#06x} de {bits} bits")
    return y.reshape(n, ch), sr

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
    y = None
    if p.suffix.lower() in WAV_EXT:
        try:
            y, sr = read_wav(p)
        except UnsupportedWav as e:
            log.info("%s; lo decodifico con afconvert", e)
    if y is None:
        if sys.platform != "darwin":
            raise RuntimeError(f"{p.suffix} solo se soporta en macOS (afconvert). Usá WAV PCM.")
        tmp = _afconvert_to_wav(p)
        try:
            y, sr = read_wav(tmp)
        finally:
            shutil.rmtree(tmp.parent, ignore_errors=True)
    y = y.mean(axis=1) if mono else y
    log.debug("cargado %s: %.1f s, %d Hz", p.name, len(y) / sr, sr)
    return np.ascontiguousarray(y), int(sr)


def decoder_info(path: str | os.PathLike) -> dict:
    """Qué herramienta decodificó el archivo (parte de la clave de reproducibilidad)."""
    import platform
    own = Path(path).suffix.lower() in WAV_EXT
    return {"tool": WAV_READER if own else "afconvert",
            "os": f"macOS {platform.mac_ver()[0]}" if sys.platform == "darwin" else sys.platform}


def encoder_offset_for(path: str | os.PathLike) -> float:
    return ENCODER_OFFSET_S.get(Path(path).suffix.lower(), 0.0)
