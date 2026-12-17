# Contrato panel ↔ motor

Única fuente de verdad del formato. Si cambia, se sube `schema_version`.

## JSON de análisis (`*.pulso.json`)

```json
{
  "schema_version": 1,
  "algorithm_version": "0.1.2",
  "analysis_id": "3f9a1c07b2e4",
  "cache_key": "sha256:…",
  "source": {
    "path": "/ruta/tema.wav",
    "content_hash": "sha256:…",
    "sample_rate": 48000,
    "duration_s": 362.4,
    "analyzed_range_s": [0.0, 362.4],
    "decoder": { "tool": "pulso-wav 1", "…": "…" },
    "encoder_offset_s": 0.0
  },
  "preset": "auto",
  "tempo": { "bpm": 128.0, "beat_period_s": 0.46875, "first_beat_s": 0.112, "confidence": 0.94, "residual_ms": 0.4 },
  "meter": { "beats_per_bar": 4, "downbeat_offset": 0, "bars_per_phrase": 8, "phrase_offset_bars": 0,
             "downbeat_confidence": 0.99, "phrase_confidence": 0.98 },
  "kick_onsets_s": [0.112, 0.581],
  "corrections": [{ "op": "shift", "n": 1 }],
  "fps": "25/1",
  "align": "previous",
  "beats": [
    { "i": 0, "t": 0.112, "level": "phrase", "has_kick": true, "frame": 2, "ticks": 20321280000 }
  ],
  "regions": [
    { "type": "no_kick", "start_s": 102.1, "end_s": 130.2 }
  ],
  "summary_text": "128,00 BPM · confianza alta · primer 1 en 0:00.11 · break sin bombo de 1:42 a 2:10",
  "warnings": []
}
```

- `level`: `phrase` | `downbeat` | `beat`. `low_conf` no es un nivel: lo decide el panel cuando `has_kick=false`.
- `kick_onsets_s`: ataques de bombo detectados. Se guardan para recalcular `has_kick` y regiones al corregir.
- `frame` y `ticks` solo aparecen si se pidió `fps`. `ticks` corresponde al frame alineado (o al tiempo exacto si `align = exact`).
  Con frame alineado, `ticks` se calcula exacto desde el número de frame (`frame_to_ticks`, sin pasar por float).
- **`beats[].frame` y `beats[].ticks` son tiempo local del archivo**, alineado como si el archivo arrancara en
  el frame 0. Sirven para el CLI y para revisar. **En Premiere mandan `markers[].seq_ticks`**, que el motor
  calcula después de `clip_to_sequence` (primero se mapea a la secuencia, después se alinea al frame).
- Si no hay grilla (pocos golpes de bombo): `tempo` y `meter` son `null`, `beats` y `regions` vacíos, y
  `source.duration_s` y `summary_text` vienen igual ("No encontré suficientes golpes de bombo.").
- `t` en segundos desde el inicio del **archivo**. El mapeo a la secuencia lo hace **el motor**
  (`clip_to_sequence`), no el panel: el panel manda los datos del clip y recibe ticks de secuencia listos.
- La conversión a frames y ticks la hace `analysis.py` cuando se pide con `fps`:
  cada beat agrega `"frame"` y `"ticks"` según el modo de alineación.

## Correcciones (no re-analizan)

Se aplican sobre `tempo` y `meter`, y se recalculan `beats`:

| Operación | Efecto |
|---|---|
| `set_one_here(t)` | El beat de la grilla más cercano a `t` pasa a ser downbeat y frase: se ajustan `downbeat_offset` y `phrase_offset_bars`. La grilla no se mueve (`first_beat_s` sigue en `[0, period)`) |
| `shift(n)` | `downbeat_offset = (downbeat_offset + n) mod beats_per_bar` |
| `double()` | `beat_period_s` ÷2; cada compás se parte en dos (aparecen "1" nuevos en el medio) y `bars_per_phrase` ×2: los inicios de frase quedan en los mismos segundos |
| `half()` | `beat_period_s` ×2; la grilla nueva arranca en un inicio de frase (`downbeat_offset = phrase_offset_bars = 0` antes de normalizar) y `bars_per_phrase` ÷2 si es par. Garantía: `half(double(a))` da los mismos niveles en los mismos tiempos que `a` |
| `nudge(ms)` | `first_beat_s += ms/1000` |

Después de cada corrección, `first_beat_s` se normaliza a `[0, beat_period_s)`. Si se corre `q` beats,
`downbeat_offset` y `phrase_offset_bars` se ajustan (con acarreo de compás) para que los "1" y las frases
no se muevan en el tiempo.

Las correcciones se guardan junto al `content_hash` (cache) para reaplicarse.

## Endpoints (Etapa 1, borrador)

`POST /analyze {path, preset?, fps, align?, clip: {in_ticks, out_ticks, start_ticks, speed, time_remap}}`
→ JSON de análisis + `markers: [{seq_ticks, level, comment, color}]` ya mapeados a la secuencia.
Si `speed ≠ 1` o `time_remap = true` → error `unsupported_clip` con mensaje para el usuario.
`POST /correct {content_hash, op, args}` → JSON actualizado.
Borrador: para devolver `markers` en `seq_ticks` va a necesitar también `clip`, `fps`, `align` y `density`
(lo mismo que `/analyze`); se cierra en Etapa 1.
`POST /click {content_hash}` → ruta del WAV de click
`GET /health` → `{ok, version}`

Todos requieren header `X-Pulso-Token`; ver "Seguridad del IPC" en `CLAUDE.md`.
Timeout del panel: 30 s para `/analyze`, 2 s para el resto.

## Reproducibilidad

El JSON guarda en `source.decoder` la herramienta usada (`pulso-wav 1` = lector WAV propio, `afconvert`) y la versión de macOS,
y en `cache_key` el hash de `content_hash + algorithm_version + preset + parámetros del preset + decoder +
encoder_offset_s` (`CLAUDE.md` §1 regla 5). La clave de los marcadores agrega `fps`, `align`, los datos del clip
y las correcciones (Etapa 1).
