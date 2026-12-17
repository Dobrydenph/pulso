# Tarea 003 — Validación sin marcas (pruebas metamórficas)

**Estado:** herramienta hecha (`engine/scripts/validate_unlabeled.py`, solo-dev). Sin cambios en el motor:
según CLAUDE.md §6 ninguna heurística nueva entra sin un tema del golden que falle. Esto sirve para **elegir qué
temas marcar**, no para dar nada por bueno.

## Qué mide (por tema, preset `auto`)

| Prueba | Propiedad | Límite |
|---|---|---|
| presets | todos los presets ponen el golpe en el mismo lugar (con octava) | 3 ms |
| shift | 0,3137 s de silencio delante corre todo exactamente eso | 1 ms |
| gain | −12 dB, misma grilla | 1 ms |
| noise | ruido a −45 dBFS, misma grilla | 2 ms |
| trim | empezar en 37,21 s: misma grilla y mismos "1" | 2 ms |
| aac | re-codificado AAC: corrimiento constante, dispersión | 1,5 ms |
| entradas | entradas de graves tras ≥ 1 s de silencio que caen en un "1" | informativo |
| ataque | arranque del golpe promedio en medios / agudos respecto de la grilla | ±5 ms |

En sintéticos, shift da ≤ 0,1 ms. 44 temas tardan ~2 min con 6 procesos.

## Resultado sobre la biblioteca local (44 temas de Epidemic Sound, 2026-12-17, algorithm 0.1.4)

8/44 sin ningún aviso, incluidos los dos del golden (Voices, Fakie). Los avisos se agrupan así:

1. **Temas que no son four-on-the-floor** (funk, swing, hip hop, post punk; confianza < 0,5): fase inestable
   (presets/shift de 130–300 ms). Pulso ya los marca con confianza baja; fuera del caso principal de v1.
2. **El "1" cambia si el audio empieza en otro lado** (confianza 0,7–0,8, 4/4): Pine Needle Potion (112),
   More than Nothing (167), Ain't Enough (116), Try Again (160; 15/17 entradas fuera del "1"). Es el hueco
   más probable del motor. **Candidatos a marcar con "1".**
3. **Ataque promedio a 5–13 ms de la grilla** en medios o agudos: Content (122,9), Ain't Enough, My Love (124),
   Keep Up (118), Almost Human (100), More than Nothing. La métrica es gruesa (otros instrumentos pegados al
   golpe la mueven): **candidatos a marcar golpe por golpe** para saber si es el motor o la métrica.
4. **shift de 1–2,5 ms** en temas reales con confianza media: muy por debajo de un frame; no se toca.

## Siguiente paso

Marcar en Premiere (ver `docs/golden-dataset.md`) los temas del grupo 2 con todos los "1", y dos del grupo 3
golpe por golpe. Con eso, el primer arreglo del "1" tiene un tema del golden que lo justifica.

## Verificación con el usuario (2026-12-17): Pine Needle Potion

Era el candidato más fuerte del grupo 2: las 3 entradas del bombo tras silencio caen un tiempo antes del "1" de
Pulso, y los cambios de acordes y crash también apuntaban un tiempo antes. **El usuario marcó el "1" de oído y
coincide con Pulso** (2 marcas, mismo frame y 1 frame). El bombo entra en anacrusa: arranca en el 4 del compás
anterior. Queda como `03_pine-needle-potion` en el golden.

Consecuencias:
- "Entradas tras silencio fuera del '1'" **no indica error**: las anacrusas son comunes. Queda como informativo.
- El cambio de acordes / crash por posición del compás tampoco sirve como verdad: la caja y el clap en 2 y 4
  disparan el detector de crash. Probado sobre Voices (acierta) y Fakie (señal demasiado débil).
- El grupo 2 sigue sin un caso confirmado. Ningún arreglo del "1" está justificado todavía.

Golden kick_grid (preset de cada meta.json): Voices =fr 56,2 / ±1fr 100 / "1" 100 · Fakie 100 / 100 / — ·
Pine Needle 50 / 100 / "1" 100.

## Comparación con BeatMarker (2026-12-17)

El usuario pasó BeatMarker (plugin de samaBR85) por dos temas y exportó los marcadores desde Premiere
(`/Volumes/Espacio de trabajo/Super audio analyzer/markers.csv` y `Tarea 3.csv`). Contra Pulso 0.1.4 a 25 fps:

| Tema | BPM BM / Pulso | Beats | ±1 frame | BM − Pulso |
|---|---|---|---|---|
| Pine Needle Potion | 112,000 / 112,000 | 489 de 651 (al CSV le faltan los beats 4, 8, 12…) | 100 % | −8 ms, estable |
| Ain't Enough | 116,000 / 116,000 | 356 / 356 | 100 % | −8 ms, estable |

- La grilla coincide y no deriva. El desfase de ~8 ms es el mismo en los dos temas: parece una diferencia fija
  entre motores (menos de ¼ de frame).
- **BeatMarker no informa el compás**: la numeración `[BM] n` es un contador (arranca en 0 o en 1). No sirve
  para validar el "1". Tampoco es verdad de terreno para el ataque: es otro algoritmo.
- El "1" de Ain't Enough sigue sin confirmar (Pulso: primer "1" en 0:10,37, avisa "fase dudosa").

## ▶ Retomar acá

El usuario **no quiere marcar a mano**. Plan propuesto, pendiente de su OK:
1. Verificar la licencia de **Beat This!** (CPJKU, ISMIR 2024): código **y** pesos. Si los pesos son
   Non-Commercial, descartarlo.
2. Si pasa: registrarlo `solo-dev` en `docs/licencias.md` y agregar en CLAUDE.md §1 la excepción
   "modelo de referencia para validación, nunca importado desde `src/pulso`".
3. Correr Beat This! y Pulso sobre los 44 temas y comparar dónde pone cada uno el "1".
   Coinciden → tema validado. No coinciden → candidato a fallo del motor.
4. Solo para los temas en desacuerdo: generar dos clicks con el "1" en lugares distintos y que el usuario
   elija de oído (un clic por tema, no marcar).
