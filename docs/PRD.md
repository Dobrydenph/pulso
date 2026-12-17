# PRD — Pulso v1

## Objetivo

> Tirás el tema en Premiere, apretás un botón y en segundos los marcadores caen exactamente en el golpe real,
> con el "1" del compás en su lugar.

Usuario: editor de aftermovies y videos musicales de electrónica (house, techno, melódico) en macOS.
Competencia directa: BeatEdit, que suele acertar el BPM pero anclar el "1" en el tiempo 2 o 3.

## El problema real

1. **Fase del compás (el "1")** — el error principal. No se resuelve solo con mejor detección de ataques.
2. **Detección contaminada** — snare, clap, hi-hat o voces se toman como golpe principal.
3. **Breaks** — sin bombo, los rastreadores inventan pulsos y llegan desfasados al drop.
4. **Desfases finos** — encoder delay de MP3/AAC, marcar el pico en vez del ataque, redondeo de frame tardío.

## Enfoque técnico

- Detectar ataques de bombo en graves (filtro de fase cero ~40–120 Hz, flanco de ataque, backtrack al inicio).
- **Ajustar una grilla rígida** (BPM + fase) sobre todos los ataques. Los marcadores se ponen sobre la grilla,
  no sobre cada ataque suelto. En breaks la grilla sigue y se marca con confianza baja.
- **Encontrar el "1"** con los cambios de energía: drops, entradas del bombo y cortes caen en el 1 de una frase
  de 8/16/32 compases.
- Validar contra Premiere, no contra un decodificador "correcto": el desfase que importa es el que ve Premiere.

## Alcance v1

### Análisis
- Clip de audio seleccionado: lee archivo fuente, `inPoint`, `outPoint`, posición en secuencia, fps.
- Opción de analizar solo el rango entre entrada y salida de la secuencia.
- Presets por género: `techno`, `house`, `melodic`, `hiphop` (rango de graves, umbrales, compás/frase típicos).
- Casos no soportados en v1 se **rechazan con mensaje claro**: clip con velocidad ≠ 100 %, time remapping,
  clip con efectos de tiempo. (Audio que viene de un archivo de video sí se soporta.)

### Resumen antes de escribir
El panel muestra, antes de tocar la secuencia:
`128,00 BPM · confianza alta · primer 1 en 0:15.32 · break sin bombo de 1:42 a 2:10`

### Marcadores por jerarquía (colores fijos)
| Nivel | Qué marca | Color sugerido |
|---|---|---|
| `phrase` | inicio de frase (8/16/32 compases) y drops | amarillo |
| `downbeat` | el 1 de cada compás | rojo |
| `beat` | tiempos 2, 3 y 4 | verde |
| `low_conf` | cualquier marcador en zona sin bombo | gris |

**Selector de densidad** (redibuja al instante, sin re-analizar): cada beat · cada 2 · cada compás · cada frase.
Densidad por defecto: cada compás. En archivos de más de 15 min, por defecto cada frase.

### Rescate instantáneo (sin re-analizar)
- `Set 1 Here`: el playhead marca el primer 1 real; se re-ancla toda la grilla.
- `Shift −1 / +1 beat`.
- `×2 / ÷2` (half-time / double-time).
- Alineación al frame: más cercano · anterior (corte anticipado, **por defecto**) · exacto (ticks).
- Nudge global ±ms / ±frames.

### Verificación al oído
**Pista de click**: el motor genera un WAV con click en cada beat (acentuado en el 1, más fuerte en frase)
y el panel lo importa en una pista de audio nueva. Se regenera con cada corrección.

### Memoria por tema
El análisis y las correcciones del usuario se guardan por hash del contenido del archivo
(no por nombre ni ruta). Mismo tema en otro proyecto = resultado instantáneo con correcciones aplicadas.

### Seguridad de la edición
- Solo se tocan marcadores propios (`[PULSO]` en comentario + color).
- Opción "Trabajar sobre una copia de la secuencia".
- "Deshacer último análisis" propio.
- Botón "Exportar diagnóstico" (log, versión de Premiere, formato del clip, JSON de análisis).

## Fuera de v1
- Distribuir clips sobre marcadores (**v1.5**, principal diferencial comercial — diseñar v1 pensando en esto).
- Modo "Set de DJ": tempo que cambia, grilla por tramos (v1.5–v2).
- Audio post-FX de la secuencia, detección de cortes de video, tonalidad, Windows.

## Criterios de aceptación v1 (sobre golden dataset de 10–15 temas)
| Métrica | Objetivo |
|---|---|
| Beats dentro de ±1 frame (25 fps) | ≥ 95 % |
| Errores de fase del "1" sin intervención | ≤ 1 tema de cada 10 |
| Errores de fase después de un `Set 1 Here` | 0 |
| Bias medio | dentro de ±5 ms |
| Tiempo de análisis de un tema de 6 min (M4 Pro) | < 3 s |
| Marcadores manuales modificados | 0, siempre |
