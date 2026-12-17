# CLAUDE.md — Proyecto Pulso

> Nombre de trabajo: **Pulso**. Motor de análisis rítmico + panel para Adobe Premiere Pro (macOS)
> que deja marcadores exactamente en el golpe real de un tema, para editar aftermovies y videos musicales.

Leé este archivo entero antes de cada tarea. Después leé `docs/PRD.md` y el documento de la etapa en curso
(`docs/ROADMAP.md`). Si algo de lo que te piden contradice este archivo, frená y preguntá.

---

## 1. Reglas que no se negocian

1. **Licencias.** Solo dependencias MIT, Apache-2.0, BSD, ISC, Unlicense, Zlib o MPL-2.0.
   Prohibido: GPL, LGPL, AGPL, licencias *Non-Commercial* (incluye pesos de modelos preentrenados), FFmpeg.
   Antes de agregar cualquier dependencia, registrala en `docs/licencias.md` con su licencia verificada,
   **incluidas las librerías nativas que trae adentro** (wheels con binarios). Si no podés verificarla, no la agregues.
   **Única excepción:** herramientas de desarrollo de la Etapa 0 que nunca se distribuyen (soundfile/libsndfile,
   librosa/soxr, matplotlib). Están marcadas `solo-dev` en `docs/licencias.md`. Nada `solo-dev` puede importarse
   desde el código que se empaqueta para el usuario.
2. **No confíes en tu memoria de la API de Premiere.** Todo código que toque Premiere (UXP o CEP)
   se escribe leyendo primero la documentación oficial guardada en `docs/adobe/`. Si la carpeta no tiene
   lo que necesitás, pedilo; no lo inventes. Cada llamada a la API de Adobe lleva un comentario con el
   archivo de `docs/adobe/` de donde salió. Cada archivo de `docs/adobe/` indica URL, fecha de descarga
   y versión de Premiere a la que corresponde. Si la versión instalada es otra, avisá antes de escribir código.
3. **La capa de Adobe es delgada.** Menos de 500 líneas de **lógica de integración con Premiere**
   (sin contar HTML, CSS ni layout de la UI). Solo lee datos del clip, escribe y borra marcadores, mueve el
   playhead e importa la pista de click. Todo cálculo —incluido el mapeo de tiempos del clip a la secuencia—
   vive en `engine/`, donde se puede testear sin abrir Premiere.
4. **Nunca se toca trabajo del usuario.**
   - El plugin solo crea, modifica o borra marcadores que él mismo creó (identificados por el prefijo
     `[PULSO]` en el comentario **y** el color asignado). Los marcadores manuales son intocables.
   - Debe existir la opción "Trabajar sobre una copia de la secuencia" (duplica la secuencia y opera en la copia).
   - "Deshacer último análisis" propio, que no dependa de que el Undo de Premiere agrupe bien las operaciones.
   - Cada análisis tiene un `analysis_id`. El comentario de cada marcador lleva `[PULSO <analysis_id>]` y se
     guarda la lista de marcadores creados. Al deshacer o re-analizar se borran solo los que siguen **idénticos**
     a como se crearon. Si el usuario movió, re-coloreó o editó uno, pasa a ser suyo: no se borra y el panel lo
     informa ("3 marcadores modificados por vos se conservaron").
   - "Idéntico" compara esta tupla, **leída de vuelta desde Premiere justo después de crear el marcador** (no lo
     que se mandó): `(ticks de inicio, duración, nombre, comentario, color, tipo)`. Nombre y comentario se
     normalizan (recorte de espacios, `\r\n` → `\n`). Así, si Premiere redondea o normaliza algo al guardar,
     no todos los marcadores parecen "modificados por el usuario".
   - Los marcadores de secuencia no se mueven si el usuario corre el clip. Al re-analizar, los viejos no
     editados se limpian por su posición guardada y los nuevos se crean en la posición actual del clip.
5. **Todo resultado es reproducible.** La clave de un análisis es:
   `content_hash + algorithm_version + preset/parámetros + decoder (herramienta y versión del sistema)`.
   La clave de los marcadores agrega `fps + modo de alineación + datos del clip (inPoint, posición, velocidad)`
   + correcciones. Todo eso se guarda en el JSON. Si cambiás el algoritmo, subí `algorithm_version`.
   El decoder de macOS puede no coincidir con Premiere en MP3/AAC: por eso el desfase se mide contra Premiere
   (golden dataset) y no se asume.
6. **Ningún cambio en `engine/` se da por terminado sin correr `pytest`** y, si toca detección,
   sin correr el benchmark (`engine/scripts/benchmark_beats.py`) y pegar la tabla en el commit.
   El benchmark sobre `data/synthetic/` solo prueba que no se rompió nada: **no valida precisión real**.
   Mientras `data/golden/` esté vacío, ninguna mejora del detector se da por buena; queda como "pendiente de golden".
7. **El motor nunca cuelga a Premiere.** Corre como proceso aparte y cada operación tiene timeout.
   El panel detecta si el motor no responde y lo muestra, pero **no asumas que el panel puede lanzar o reiniciar
   procesos**: en UXP probablemente no pueda. El dueño del ciclo de vida del motor es **launchd** (LaunchAgent).
   Diseño preferido, a verificar en Etapa 2:
   - **Activación por socket** (`Sockets` en el plist): launchd escucha en un puerto fijo y arranca el motor
     recién cuando llega el primer request. El motor se cierra solo tras 20 min sin uso. No queda Python
     ocupando memoria todo el día. Con activación por socket, **el motor no hace `bind()`**: recibe el socket ya
     abierto de launchd (`launch_activate_socket`). Si hiciera `bind()` al mismo puerto, chocaría con
     "dirección en uso". El motor tiene que soportar los dos modos: socket heredado de launchd o `bind()` propio
     (desarrollo local, o si la activación por socket no funciona en Python).
     Ojo: Python no expone `launch_activate_socket`. En Etapa 2 hace falta llamarla con `ctypes` sobre
     `libSystem` para recibir el descriptor del socket (y armar el `socket.socket` con `fileno=`).
   - Si la activación por socket no funciona: `KeepAlive = {SuccessfulExit: false}` (reinicia solo si se cae,
     no si se cierra bien) + `ThrottleInterval` ≥ 10 s, para que un bug de arranque no entre en loop.
     **Nunca `KeepAlive: true` a secas.**
   - Desde el primer instalador: script de desinstalación que descarga el LaunchAgent y borra sus archivos.

### Fuera de alcance en v1 (no lo propongas ni lo implementes)
- Análisis de video (cortes, flashes, fundidos).
- Lectura del audio procesado de la secuencia (post-FX, auto-bounce).
- Tonalidad, EQ, estructura musical más allá de frases fijas de N compases.
- Tempo variable automático y modo "Set de DJ" (v1.5).
- Distribuir clips sobre marcadores (v1.5).
- Windows, auto-updater, licenciamiento.
- Modelos de ML, salvo que el golden dataset demuestre que el DSP no alcanza (ver `docs/ROADMAP.md`).

## 2. Arquitectura

```
[Premiere Pro (macOS)]
  └─ panel/  (UXP primario, CEP solo si UXP no alcanza — decidir en Etapa 2)
       lee clip, rango, fps · escribe/borra marcadores · importa pista de click
                    │  IPC local: HTTP en 127.0.0.1 (ver "Seguridad del IPC")
                    ▼
[engine/]  proceso nativo fuera de Adobe
  Etapa 0–3: Python (numpy, scipy; soundfile y librosa* solo en scripts/tests)
  Después:   Rust, solo cuando el algoritmo esté cerrado
```
\* librosa (ISC) se usa en Etapa 0 para los detectores de referencia. El detector propio no debe depender de ella.

Contrato entre panel y motor: `docs/contrato-motor.md`. Es la única fuente de verdad del formato JSON.

**Seguridad del IPC** (el mecanismo exacto se cierra en Etapa 2; ver `docs/ROADMAP.md`):
- El motor escucha solo en `127.0.0.1`, en un **puerto fijo** configurable (por defecto `47811`). Fijo porque
  el manifiesto UXP probablemente exija declarar el dominio y puerto, y porque lo necesita la activación por socket.
- Token aleatorio (≥ 128 bits), compartido entre motor y panel por un archivo que el panel pueda leer sin
  diálogos. **El token es estable:** se genera solo si el archivo no existe (instalación o primer arranque) y
  sobrevive a los apagados por inactividad. No se rota en cada arranque: eso crearía carreras justo cuando
  launchd despierta al motor. Dónde vive ese archivo depende de lo que permita el sandbox de UXP (verificar en Etapa 2; candidato:
  la carpeta de datos del propio plugin). El archivo se escribe de forma **atómica** (temporal + rename) con
  permisos `600`. Si un request falla con 401 o no conecta, el panel relee el archivo una vez y reintenta.
- El token va **solo en el header** `X-Pulso-Token`, nunca en la URL (se filtra en logs).
- Se valida `Host` = `127.0.0.1:<puerto>` exacto (bloquea DNS rebinding).
- Se rechaza todo `Origin` que no sea el que envía el panel (averiguar en Etapa 2 qué manda UXP realmente,
  o si no manda ninguno, para no bloquearse a sí mismo). Sin headers CORS permisivos.
- El motor solo lee los archivos que el panel le indica y solo escribe en su carpeta de cache.

## 3. Estructura del repo

```
CLAUDE.md                 este archivo
docs/
  PRD.md                  qué hace el producto y por qué
  ROADMAP.md              etapas y criterios de salida
  contrato-motor.md       JSON de análisis y endpoints
  golden-dataset.md       cómo marcar y exportar referencias desde Premiere
  licencias.md            registro de dependencias y licencias
  adobe/                  documentación oficial de Adobe (la agrega el usuario)
engine/
  src/pulso/
    audio_io.py           lectura de audio (WAV con lector propio; afconvert en macOS para el resto)
    detectors.py          full_onsets, full_beats, kick_attack
    grid.py               ajuste de grilla, fase del compás, confianza (+ frases fijas de N compases, ya hecho:
                          se usa para encontrar el "1"; no se amplía sin un caso del golden que lo pida)
    analysis.py           arma el JSON de análisis (contrato)
    click_track.py        genera la pista de click WAV
    metrics.py            métricas del benchmark
    markers_io.py         lee marcadores exportados de Premiere (CSV)
    synth.py              audio sintético con golpes en tiempos exactos
  scripts/
    benchmark_beats.py    compara detectores contra el golden dataset
    make_synthetic.py     genera la suite de audio sintético
    analyze.py            CLI: analiza un archivo y escribe el JSON + click
  tests/                  pytest
data/
  golden/                 temas reales + marcadores manuales (no se suben al repo)
  synthetic/              se genera con make_synthetic.py
panel/                    se crea en Etapa 2
```

## 4. Comandos

```bash
cd engine
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                       # tests sintéticos
python scripts/make_synthetic.py             # genera data/synthetic/
python scripts/benchmark_beats.py ../data/synthetic   # benchmark sobre sintéticos
python scripts/benchmark_beats.py ../data/golden      # benchmark sobre temas reales
python scripts/analyze.py tema.wav --fps 25 --out tema.pulso.json --click tema.click.wav
```

## 5. Convenciones

- Tiempos internos siempre en **segundos (float64)** relativos al inicio del archivo de audio.
  La conversión a ticks de Premiere (254.016.000.000 por segundo) y a frames se hace en un solo lugar
  (`analysis.py`, funciones `seconds_to_ticks` y `snap_to_frame`). No dupliques esa lógica.
- Frame rates no enteros se representan como fracción (`24000/1001`, `30000/1001`), nunca como 23.976 redondeado.
- **Alineación por defecto: `previous`** (el frame que contiene el golpe; el corte nunca llega tarde).
  `nearest` y `exact` son opciones del usuario. `previous` tiene una tolerancia de 0,5 ms: un golpe que cae
  menos de 0,5 ms antes del borde de un frame va a ese frame, para que el ruido numérico o de decodificación
  no tire el corte un frame entero atrás.
- **Orden de operaciones:** primero se pasa el tiempo del archivo a tiempo de secuencia, después se alinea al frame.
  Nunca se alinea sobre el tiempo local del archivo.
- Drop-frame (29.97 DF / 59.94 DF) solo cambia cómo se *escribe* el timecode, no dónde cae cada frame.
  Internamente se trabaja con frames y ticks; el drop-frame solo se trata al leer o mostrar timecode
  (`markers_io.py`).
- **Mapeo clip → secuencia en un solo lugar** (`engine`, función `clip_to_sequence`, Etapa 1):
  `t_secuencia = posición_del_clip + (t_archivo − inPoint)`, y solo marcadores entre inPoint y outPoint.
  Clips con velocidad ≠ 100 % o time remapping se rechazan con mensaje claro en v1.
- Idioma: código y nombres en inglés; docs, mensajes al usuario y comentarios explicativos en español.
- Cada función de detección devuelve `numpy.ndarray` de tiempos ordenados, sin duplicados.
- Nada de `print` en `src/`; usar `logging`.

## 6. Cómo trabajar

- Tareas chicas, una por vez. Antes de escribir código, decí en 3–5 líneas qué vas a hacer y qué archivos tocás.
- Si un test falla, arreglá la causa; no aflojes la tolerancia del test sin explicarlo y pedir aprobación.
- Si una decisión de producto no está en `docs/PRD.md`, preguntá en vez de decidir.
- **Anti-sobreingeniería:** no agregues heurísticas, parámetros ni módulos nuevos sin un tema real del golden
  dataset que falle sin ellos. Nombrá el tema y la métrica que mejora.
