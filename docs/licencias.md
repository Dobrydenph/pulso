# Registro de dependencias

Toda dependencia entra acá antes de usarse. Verificar la licencia en el repositorio oficial, no de memoria.

`Alcance`: **producto** = puede terminar en lo que se distribuye · **solo-dev** = solo desarrollo y benchmark,
nunca se empaqueta ni se importa desde código de producto.

| Paquete | Licencia del paquete | Binarios nativos que trae | Alcance | Verificado |
|---|---|---|---|---|
| numpy | BSD-3-Clause | OpenBLAS (BSD) | producto (hasta Rust) | pendiente |
| scipy | BSD-3-Clause | varios (BSD/MIT) | producto (hasta Rust) | pendiente |
| soundfile | BSD-3-Clause | **libsndfile (LGPL-2.1)** | **solo-dev** | pendiente |
| librosa | ISC | arrastra **soxr** (python-soxr / libsoxr: LGPL-2.1, verificar), numba (BSD), audioread (MIT) | **solo-dev** | pendiente |
| matplotlib | PSF-based (permisiva) | — | **solo-dev** | pendiente |
| pytest | MIT | — | **solo-dev** | pendiente |
| afconvert | herramienta del sistema macOS | — (no se distribuye) | solo-dev | n/a |

**Hoy, todo lo que lee audio en el motor de Python es `solo-dev`.** Antes de distribuir algo (aunque sea una beta
en Python), la lectura de audio pasa a AVFoundation/AudioToolbox (macOS) o a Symphonia (MPL-2.0) en Rust.


## Prohibidas
GPL, LGPL (salvo la nota de arriba, solo en desarrollo), AGPL, cualquier *Non-Commercial*.
Ejemplos conocidos: Essentia (AGPL), aubio (GPL), Rubber Band (GPL), FFmpeg (LGPL/GPL + patentes),
madmom (código BSD pero **pesos de modelos no comerciales**).
Para cualquier modelo ML: verificar por separado la licencia del código y la de los pesos.

## Al pasar a Rust
Desde el primer commit del motor en Rust, `cargo-deny` en CI con la lista de licencias permitidas
(falla el build si un crate transitivo trae una licencia no permitida).
