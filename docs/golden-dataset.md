# Cómo armar el golden dataset

El benchmark compara los detectores contra marcas tuyas, hechas a mano en Premiere.
La calidad del producto depende de que estas marcas sean buenas.

## Qué temas elegir (10–15)
- Los 3 donde BeatEdit falló seguro.
- Techno con bajo 808 o bajo sostenido (el que más confunde al detector de graves).
- House con clap fuerte en 2 y 4.
- Melódico o progresivo con intro larga sin bombo.
- Un tema con *pickup* o redoble antes del primer 1.
- Un tema con break largo y drop.
- Algo fuera de la electrónica 4/4 que uses (hip hop, reggaetón) para ver dónde se rompe.
- 2 o 3 de ellos **también en MP3 y AAC/M4A** (el mismo tema), para medir el encoder delay.

## Cómo marcar
1. Secuencia nueva a 25 fps (o la que uses siempre; anotala). El tema arrancando en 00:00:00:00, sin recortar.
2. Ampliá la forma de onda al máximo práctico. Marcá **el inicio del ataque** del bombo, no el pico.
3. No hace falta marcar todos los beats del tema. Alcanza con:
   - los primeros 16 compases con bombo,
   - 8 compases después de cada break (el re-enganche),
   - 8 compases en el medio.
4. En las marcas que sean **el 1 del compás**, poné como nombre del marcador `1`.
   El resto, sin nombre o `b`.
5. Marcá también el primer 1 de cada frase grande o drop con nombre `F`.

## Cómo exportar
Panel de marcadores → exportar como CSV (en Premiere: *Archivo › Exportar › Marcadores*;
verificá el nombre exacto del menú en tu versión).
El lector (`markers_io.py`) acepta el CSV de Premiere con timecode `HH:MM:SS:FF` y también un CSV simple
con una columna `time_s` y una opcional `label`.

## Dónde guardarlo
```
data/golden/
  01_nombre-del-tema/
    audio.wav            (o .mp3 / .m4a)
    markers.csv
    meta.json            {"fps": "25", "preset": "techno", "notes": "BeatEdit ancla en el 3"}
```
- `fps`: el de la secuencia donde marcaste. Para no enteros usá fracción: `"24000/1001"`, `"30000/1001"`.
- `preset`: `techno`, `house`, `melodic`, `hiphop` o `auto` (si falta, `auto`). El benchmark analiza con ese preset.

Si el mismo tema está en varios formatos, carpetas separadas con el mismo `markers.csv`.
`data/` no se sube al repo (está en `.gitignore`): son temas con derechos.
