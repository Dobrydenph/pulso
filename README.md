# Pulso

Marcadores en el golpe real para Premiere Pro. Etapa 0: validación del algoritmo en Python.

Empezá por `CLAUDE.md` (reglas del proyecto) y `docs/PRD.md` (qué construimos).

## Primeros pasos en tu Mac

```bash
cd engine
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                    # tiene que pasar todo
python scripts/make_synthetic.py          # audio de prueba en data/synthetic/
python scripts/benchmark_beats.py ../data/synthetic
```

Probar con un tema tuyo:

```bash
python scripts/analyze.py ~/Music/tema.m4a --fps 25 --out tema.pulso.json --click tema.click.wav
```

Importá `tema.click.wav` en Premiere debajo del tema y escuchá si el click cae en el bombo.

## Primer mensaje sugerido para Claude Code

> Leé CLAUDE.md, docs/PRD.md y docs/ROADMAP.md. Corré los tests y el benchmark sintético y contame el estado.
> Después vamos a armar el golden dataset siguiendo docs/golden-dataset.md.
