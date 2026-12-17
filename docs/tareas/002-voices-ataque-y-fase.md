# Tarea 002 — Primer tema real del golden: ataque del bombo y fase (hecha)

**Origen:** golden `01_voices-strlght` (Epidemic Sound, techno 124 BPM, bajo en semicorcheas, hi-hat abierto
en el contratiempo). Primer tema real que falló. Regla anti-sobreingeniería: tema y métricas nombrados abajo.

## Qué se encontró (algorithm 0.1.2)

Verdad establecida con 5 pruebas independientes de Pulso y de las marcas manuales: entradas de graves después
de silencio (30,98 / 61,95 / 92,92 / 178,08 s), arranque del tema, barrido de tono del bombo, beat promedio
sincronizado y marcas manuales. Ataque físico del bombo = click en agudos + knock en 150–1000 Hz; el sub entra
~16,7 ms después (MAD 0,1 ms en 280 golpes).

| Problema | Síntoma |
|---|---|
| Ataque tarde | Grilla 16,7 ms después del click → con `previous`, 1 frame tarde en el 42 % de los golpes a 25 fps |
| Fase según preset | `auto`, `house`, `melodic`, `hiphop` trabados en el contratiempo; solo `techno` acertaba |
| Benchmark | Comparaba en segundos contra marcas que Premiere guarda en el inicio del frame → castigaba marcas válidas |

Causa: `_refine_attack` buscaba la mayor subida de energía en la señal completa. Con bajo rodante la señal está
llena de graves que oscilan y la subida caía en cualquier ciclo del bajo o en la entrada del sub. Con los ataques
dispersos, la fase la ganaba otra semicorchea.

## Qué se hizo

1. **Benchmark frame contra frame** (commit `0c3cb9e`): si las marcas vienen de timecode, el detector se alinea
   como el producto (`previous`) y se comparan frames. Columna nueva `=fr%`. Los ms se miden contra el centro del frame.
2. **Ataque en la banda del click/knock** (commit `999ca8d`): `kick_attack` busca el inicio en 200–2500 Hz,
   medido contra el máximo de los 8 ms previos, con compensación de medio RMS; si no hay subida clara, el método
   anterior. Caso sintético nuevo `techno_rolling_layered_124` que reproduce el problema. `algorithm_version` 0.1.3.
   Probado y descartado: pesar los ataques por su transitorio (no cambiaba nada).

## Resultado (golden 01_voices-strlght, `kick_grid`)

| Preset | =fr% | ±1fr% | "1"% |
|---|---|---|---|
| techno | 28,1 → **56,2** | 93,8 → **100** | 100 → 100 |
| auto / house / hiphop | 0 → **56,2** | 0 → **100** | 0 → **100** |

Grilla − ataque físico: +16,7 → **+0,2 ms**. Contra las marcas manuales queda la misma distribución que tiene el
ataque físico (18 en el frame, 11 un frame antes, 3 uno después): ese 44 % es error de marcado, no de Pulso.
Sintético: `kick_grid` 100 % sin cambios. Tema de 6 min: 0,51 s.

## Segundo tema: `02_fakie-dj-eely` (138 BPM, sub que entra ~37 ms después del click y sube lento)

Con la banda angosta del preset `techno` (40–110 Hz) el candidato de graves aparecía hasta +72 ms después del
click, fuera de la ventana de búsqueda de 45 ms: la grilla quedaba 48 ms tarde (1–2 frames). Con `auto` acertaba.
Arreglo: la búsqueda del ataque en banda mira 80 ms hacia atrás (65 ms no alcanzaba; 80 y 95 sí, sin regresiones).
Caso sintético `delayed_sub_138` y test nuevo `test_grid_same_for_all_presets`: dónde cae el golpe no puede
depender del preset. `algorithm_version` 0.1.4. Fakie con `techno`: =fr 0 → **100 %**, ±1fr 66,7 → **100 %**.

## Abierto

- **Un solo tema real.** No dar el arreglo por validado hasta tener 2–3 temas más de techno y alguno de house.
- **Kicks sin click** (808 puro): el refinamiento vuelve al método viejo. Sin caso en el golden todavía.
- **Frase corrida tras el break:** el drop de Voices cae en el compás 92 (no múltiplo de 8). Pulso lo marca como
  "1" de compás, no como frase. Frases variables están **fuera de alcance de v1** (`CLAUDE.md`).
- **Confianza:** con el arreglo la fase sale bien con todos los presets; no hay caso que justifique tocarla.
- **Marcas del golden:** en Voices faltan los nombres `1`; los tramos de 1:33 y 2:58 tienen un beat de cada dos
  (inflan `Extra` y bajan `Prec70%`).
