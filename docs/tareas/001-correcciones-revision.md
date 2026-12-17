# Tarea 001 — Correcciones de la revisión de código (Etapa 0)

**Origen:** revisión externa del código (Gemini), verificada. Los bugs son reales; los tests actuales no los atrapan.
**Regla:** seguí `CLAUDE.md` §6. Antes de cada bloque, decí en 3–5 líneas qué vas a tocar. Un commit por bloque.
Cada bug arreglado lleva un test que **falle antes del arreglo** y pase después.

---

## Bloque A — Bugs de correcciones de grilla (prioridad alta)

### A1. `phrase_offset_bars` se corre al normalizar `first_beat_s` (`analysis.py`, `rebuild_beats`)
Cuando `first_beat_s` sale de `[0, period)` se recalcula `downbeat_offset` con `q`, pero no se ajusta
`phrase_offset_bars`. Si `downbeat_offset + q` cruza un borde de compás, todas las frases quedan corridas 1 compás.

Ejemplo: `first_beat_s=0.1, period=0.5, downbeat_offset=0, phrase_offset_bars=0, bpb=4, bpp=8`,
`nudge(-300 ms)` → `q=-1`, `downbeat_offset=3`, y las frases se corren un compás.

Arreglo: `bar_shift = (downbeat_offset + q) // bpb` (división entera de Python, redondea hacia −∞), luego
`phrase_offset_bars = (phrase_offset_bars + bar_shift) % bars_per_phrase` y recién ahí `downbeat_offset %= bpb`.

### A2. `double` y `half` no ajustan `phrase_offset_bars` (`analysis.py`, `apply_correction`)
Mismo problema. En `double`, `downbeat_offset * 2` puede pasar de `bpb` y sumar compases.
Definí qué tiene que pasar con las frases en `double`/`half` para que **`half(double(a))` devuelva exactamente
los mismos niveles (`beat`/`downbeat`/`phrase`) en los mismos tiempos que `a`**.

### Tests a agregar o endurecer (`engine/tests/test_engine.py`)
- `test_nudge_negative_keeps_downbeats` y `test_double_half_roundtrip`: comparar también los tiempos con
  `level == "phrase"`, no solo `level != "beat"`.
- Nuevo: nudge positivo y negativo que crucen un borde de compás, verificando downbeats **y** frases.
- Nuevo: `shift(+1)` cuatro veces vuelve exactamente al estado original (niveles incluidos).

---

## Bloque B — Benchmark con `meta.json` real (prioridad alta: bloquea el golden dataset)

### B1. `metrics.evaluate` revienta con `"fps": "24000/1001"`
Hace `1.0 / float(fps)`. Usar `float(parse_fps(fps))`. Revisar cualquier otro `float(fps)` en el repo.

### B2. `benchmark_beats.py` ignora el preset
`run_track` siempre llama `analyze_signal(y, sr)` con `auto` (88–176 BPM). Leer `"preset"` de `meta.json`
(si no está, `auto`) y pasarlo. Actualizar `docs/golden-dataset.md` para que el ejemplo de `meta.json`
incluya `"preset"`.

### Tests
- `evaluate` con `fps="24000/1001"` y con `fps=25`.
- Benchmark sobre una carpeta temporal con `meta.json` que tenga `"fps": "30000/1001"` y `"preset": "hiphop"`.

---

## Bloque C — Búsqueda gruesa de BPM en temas largos (`grid.py`, `fit_grid`)

El paso grueso de 0,05 BPM con 48 bins emborrona el pico en temas largos. Con un BPM real a mitad de paso
(error de 0,025), la deriva acumulada es de 0,15 beats en 6 min, 0,25 en 10 min y 0,375 en 15 min.
En extended mixes con BPM decimal (127,97, por ejemplo) el pico verdadero puede perder contra un alias o caer
fuera de la ventana fina `b0 ± 0,1`.

**Primero el test, después el arreglo:**
- Agregar a `synth.py` un caso largo (≥ 10 min) con BPM decimal (por ejemplo, 127,97) y bajo en contratiempo.
- Confirmar que falla o que pierde precisión con el código actual. **Si pasa bien, no cambies `fit_grid`:**
  dejá el test y anotá el resultado en este archivo.
- Si falla, el arreglo más simple: paso grueso de 0,01 BPM, o evaluar el histograma grueso sobre un tramo de
  60–90 s y refinar con el tema completo. Medir el tiempo: tema de 6 min < 3 s (criterio del PRD).

**Resultado (hecho):** falla con el código viejo, y peor que lo previsto: no pierde precisión, **traba otro tempo**.
Con paso grueso 0,05 (grilla real de bajo en contratiempo, `Case` de `synth.py`):

| BPM real | 12 min | 15 min |
|---|---|---|
| 127,97 | ok | 149,30 BPM ✗ |
| 127,925 (mitad de paso) | 109,65 BPM ✗ | 109,65 BPM ✗ |
| 124,03 | 141,75 BPM ✗ | 141,75 BPM ✗ |
| 140,01 | ok | ok |

Arreglo: paso grueso 0,01 BPM (lo demás igual). Los 10 casos dan el BPM exacto, error máx 0,6 ms y "1" 100 %.
Tiempo de `analyze_signal`: tema de 6 min 0,50 s; 15 min 1,5 s. Caso nuevo en `CASES`: `extended_decimal_127_925`
(12 min). `algorithm_version` 0.1.2.

---

## Bloque D — Menores (una sola pasada, sin cambiar la detección)

1. `analyze_file`: incluir `encoder_offset_s` en el `cache_key`.
2. `analyze_file` / `analyze_signal`: cuando `fit is None`, devolver igual `source.duration_s` y un
   `summary_text` ("No encontré suficientes golpes de bombo").
3. `analysis_id`: `secrets.token_hex(6)`.
4. `click_track.py`: borrar la condición muerta en `shapes[...]` (las dos ramas devuelven `b["level"]`).
   Reemplazar `soundfile.write` por el módulo `wave` de la stdlib (PCM 24 bits), porque soundfile es `solo-dev`.
5. `markers_io.py`: detectar el delimitador mirando **solo la primera línea** (el encabezado), no 2000 caracteres.
   Test con un CSV separado por tabs cuyos comentarios tengan muchas comas.
6. `seconds_to_ticks`: agregar `frame_to_ticks(n, fps: Fraction)` exacto con `Fraction` y usarlo en
   `with_frames` cuando `align != "exact"`. Test con 29,97 a 3 horas.
7. `docs/contrato-motor.md`:
   - `set_one_here`: describir lo que hace el código (ajusta `downbeat_offset` y `phrase_offset_bars`;
     `first_beat_s` queda en `[0, period)`).
   - `cache_key`: alinear con `CLAUDE.md` §1 regla 5 (incluye parámetros del preset y `encoder_offset_s`).
   - `POST /correct`: va a necesitar también `clip`, `fps`, `align` y `density` para devolver `markers` en
     `seq_ticks`. Anotarlo como borrador de Etapa 1.
   - Aclarar que `beats[].frame` y `beats[].ticks` son tiempo **local del archivo** (útiles para el CLI);
     en Premiere manda `markers[].seq_ticks`, calculado después de `clip_to_sequence`.
8. `CLAUDE.md` §1 regla 7: anotar que Python no expone `launch_activate_socket`; en Etapa 2 hace falta
   `ctypes` sobre `libSystem` para recibir el descriptor del socket.

---

## Fuera de esta tarea (NO tocar todavía)

Estas fragilidades son reales, pero por la regla anti-sobreingeniería **se miran solo si un tema del
golden falla por eso**. Quedan anotadas para saber dónde buscar:

| Dónde | Riesgo | Síntoma en el benchmark |
|---|---|---|
| `detectors.kick_attack` | Umbral contra el percentil 99,5 de todas las muestras: con poco bombo, entra ruido | `Extra` alto, `Prec70%` bajo |
| `detectors._refine_attack` | Busca en espectro completo hasta 45 ms antes: un hi-hat o clap adelantado puede ganarle al bombo | `Bias ms` negativo grande, `Jit ms` alto |
| `detectors.low_band_envelope` | RMS de 10 ms no cubre un ciclo de 40 Hz: rizado con sub-bajo sostenido | falsos bombos en temas con 808 |
| `grid._offset_by_change` | Muchos cambios chicos repetidos pueden ganarle a pocos drops grandes | `"1"%` bajo: **candidato n.º 1 si falla la fase** |
| `grid.fit_grid` (confianza) | Si la grilla se trabara al contratiempo, la confianza igual daría alta | `Bias ms` ≈ ±medio beat |
| `synth.py` | No simula limitador de mastering, colas de reverb ni groove | — |

## Criterio de terminado
- `pytest` pasa completo, con los tests nuevos.
- `python scripts/benchmark_beats.py ../data/synthetic` corre sin errores; pegar la tabla PROMEDIO en el
  commit del bloque C (o en el último commit si C no cambió código).
- Actualizar `docs/ROADMAP.md` (Etapa 0) con una línea: "Tarea 001 hecha".
