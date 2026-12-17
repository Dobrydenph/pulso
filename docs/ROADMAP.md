# Roadmap

Cada etapa tiene criterio de salida. No se pasa a la siguiente sin cumplirlo.

## Etapa 0 — Validar el algoritmo en Python  ← ESTAMOS ACÁ
**Retomar desde:** `docs/tareas/003-validacion-sin-marcas.md`, sección "▶ Retomar acá" (validar el "1" con Beat This!, sin marcas a mano).
- [x] Motor base: 4 detectores, grilla, fase del compás, pista de click, métricas, benchmark.
- [x] Suite de audio sintético con golpes en tiempos exactos (46 tests pasan).
- [x] Resultado sintético: `kick_grid` 100 % en ±1 frame, error máx < 1 ms, "1" y frases correctos en los 4 casos
      (incluye bajo en contratiempo, clap fuerte, intro larga con redoble). Tema de 6 min: 0,6 s.
      **Ojo:** el audio sintético es fácil. La prueba real es el golden dataset.
- [x] Tarea 001 hecha (`docs/tareas/001-correcciones-revision.md`): correcciones de grilla, benchmark con
      `meta.json` real, paso grueso de BPM 0,01 (caso de 12 min), menores. 148 tests pasan. `algorithm_version` 0.1.2.
- [ ] Armar golden dataset de 10–15 temas reales (ver `golden-dataset.md`).
      Primer tema: `01_voices-strlght` (techno 124). Tarea 002 hecha: ataque del bombo y fase corregidos
      (`kick_grid` ±1 frame 100 % con todos los presets, era 0 % con `auto`).
      Segundo tema: `02_fakie-dj-eely` (138, sub retrasado): `techno` llegaba 48 ms tarde, corregido (0.1.4).
      Faltan 8–13 temas.
      Validación sin marcas (Tarea 003): candidatos a marcar elegidos sobre 44 temas.
      Tercer tema: `03_pine-needle-potion` (112, bombo en anacrusa): el "1" de Pulso era correcto.
- [x] Tarea 004: lectura de audio sin soundfile (LGPL). Muestras idénticas bit a bit.
- [ ] Incluir 2–3 temas también en MP3 y AAC para medir el desfase contra Premiere.
- [ ] Correr benchmark y ajustar.

**Salida:** `kick_grid` ≥ 95 % en ±1 frame sobre el golden, fase correcta en ≥ 9 de 10 temas,
y el desfase MP3/AAC medido y compensado.
Si no se llega: evaluar separación percusivo/armónico (HPSS) o modelo ML local con licencia comercial
verificada (código **y** pesos).

## Etapa 1 — Motor como servicio local
- CLI `analyze.py` estable (ya existe en versión básica).
- Servidor HTTP en 127.0.0.1 con token efímero, endpoints del contrato.
- Cache por hash de contenido; guardado de correcciones.
- Timeouts, health check, logs.

**Salida:** el panel de prueba (o `curl`) obtiene análisis, aplica `Set 1 Here`, cambia densidad
y recibe marcadores nuevos en < 100 ms sin re-analizar.

## Etapa 2 — PoC en Premiere (antes de construir UI)
Verificar en la versión instalada de Premiere, con la documentación de `docs/adobe/`:
- Crear, editar y borrar marcadores de secuencia; color y comentario; precisión real en ticks.
- Cuántos marcadores por segundo se pueden escribir sin que Premiere se ponga lenta (probar 500, 2.000, 15.000).
- Comportamiento del Undo con escrituras en lote.
- Duplicar secuencia desde el panel.
- Importar un WAV y ponerlo en una pista de audio nueva.
- Comunicación con 127.0.0.1 desde UXP (y desde CEP como alternativa).
- Leer velocidad / time remapping del clip para poder rechazarlo.
- **IPC dentro del sandbox de UXP:** ¿el manifiesto (`network.domains` o equivalente) acepta `127.0.0.1` con
  puerto fijo? ¿y con cualquier puerto? ¿Qué header `Origin` manda UXP en un `fetch`? ¿Desde qué carpeta puede
  el panel leer un archivo sin diálogo (para el token)?
- **launchd:** ¿funciona la activación por socket con el motor en Python? Si no, KeepAlive con `SuccessfulExit: false`.
- **Round-trip de marcadores:** crear 20 marcadores con comentarios con espacios, saltos de línea y tildes, en
  ticks no alineados a frame; leerlos de vuelta y comparar campo por campo qué cambia Premiere.
  Anotar qué devuelve la creación: ¿una referencia o ID del marcador, o hay que buscarlo por posición?
  Después guardar, cerrar y reabrir el proyecto, y volver a comparar: el redondeo no puede cambiar.

**Salida:** documento `docs/poc-premiere.md` con qué funciona, qué no, y la decisión UXP vs CEP.

## Etapa 3 — Vertical slice
Clip en Premiere → motor → marcadores por jerarquía + pista de click → rescate → deshacer propio.

**Salida:** usarlo en un aftermovie real de principio a fin sin volver a BeatEdit.

## Etapa 4 — Producto v1
UI compacta, presets por género, memoria por tema, diagnóstico, empaquetado y firma para macOS.

## Después
v1.5 distribuir clips sobre marcadores · modo Set de DJ · port del motor a Rust · licenciamiento.

Antes de distribuir: puerto alto poco usado, configurable, y plan B si está ocupado en la máquina del cliente
(el motor prueba una lista corta de puertos declarados en el manifiesto y anota cuál tomó en el archivo del token).
