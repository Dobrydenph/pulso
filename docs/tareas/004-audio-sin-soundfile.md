# Tarea 004 — Lectura de audio sin soundfile

**Estado:** hecha. Sin cambios de resultados (`algorithm_version` sigue en 0.1.4).

## Por qué
`soundfile` trae libsndfile (LGPL-2.1), prohibida en lo que se distribuye (CLAUDE.md §1). `audio_io.py` la
importaba: era el último bloqueo de licencias en el código de producto.

## Qué cambió
- `audio_io.read_wav`: lector RIFF/WAVE propio, sin dependencias. PCM 8 (sin signo) / 16 / 24 / 32 bits,
  float 32 / 64, `WAVE_FORMAT_EXTENSIBLE`, bloques de tamaño impar, tamaño de `data` abierto (0 o 0xFFFFFFFF).
  Escala igual que libsndfile.
- Todo lo demás (AIFF, FLAC, MP3, AAC, M4A, MP4, MOV, CAF y WAV con códecs como ADPCM) → `afconvert` a WAV float
  y el mismo lector. Fuera de macOS solo WAV PCM/float.
- `decoder_info`: `pulso-wav 1` para WAV (antes `soundfile x.y`). Cambia la clave de cache de los WAV: correcto,
  cambió el decodificador.
- `pyproject.toml`: soundfile sale de las dependencias del producto; queda en `dev` y `bench`.

## Verificación
- Muestras **idénticas bit a bit** a soundfile en WAV PCM 8/16/24/32, float, double, EXTENSIBLE 24/float, AIFF,
  FLAC, WAV ADPCM, mono y estéreo, y en el MP3 de Voices.
- Tests nuevos: equivalencia por formato, bloques raros, WAV ilegibles, y que `src/pulso` no importe soundfile,
  librosa, matplotlib ni soxr. Con el código anterior fallan 3. 188 tests pasan.
- Benchmark sintético y golden: idénticos a antes.
- 6 min estéreo 24 bits: 0,14 s (soundfile 0,10 s).
