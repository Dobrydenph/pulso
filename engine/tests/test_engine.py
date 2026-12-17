"""Tests con audio sintético: la verdad se conoce al sample."""
import csv
import io
import sys
from fractions import Fraction

import numpy as np
import pytest

from pulso.analysis import (analyze_signal, apply_correction, filter_density, parse_fps, rebuild_beats,
                            seconds_to_ticks, snap_to_frame, with_frames)
from pulso.click_track import render_clicks
from pulso.detectors import kick_attack
from pulso.markers_io import read_markers, timecode_to_seconds
from pulso.synth import CASES, render

FRAME_25 = 1 / 25


@pytest.fixture(scope="module", params=CASES, ids=[c.name for c in CASES])
def case(request):
    y, sr, truth = render(request.param)
    return request.param, y, sr, truth, analyze_signal(y, sr)


def _nearest_err(det, ref):
    det = np.asarray(det)
    return np.array([det[np.argmin(np.abs(det - r))] - r for r in ref])


# ---------------------------------------------------------------- precisión de la grilla

def test_bpm_exact(case):
    c, *_, a = case
    assert abs(a["tempo"]["bpm"] - c.bpm) < 0.01


def test_grid_within_2ms(case):
    _, _, _, truth, a = case
    err = _nearest_err([b["t"] for b in a["beats"]], truth.beats)
    assert np.abs(err).max() < 0.002, f"error máx {np.abs(err).max()*1000:.2f} ms"


def test_downbeats_correct(case):
    _, _, _, truth, a = case
    dbs = [b["t"] for b in a["beats"] if b["level"] in ("downbeat", "phrase")]
    assert np.abs(_nearest_err(dbs, truth.downbeats)).max() < 0.005


def test_phrases_correct(case):
    _, _, _, truth, a = case
    ph = [b["t"] for b in a["beats"] if b["level"] == "phrase"]
    assert np.abs(_nearest_err(ph, truth.phrase_starts)).max() < 0.005


def test_no_kick_regions_detected(case):
    _, _, _, truth, a = case
    regions = [(r["start_s"], r["end_s"]) for r in a["regions"]]
    for s, e in truth.no_kick:
        # el inicio puede ser antes (silencio previo a la música también es zona sin bombo)
        assert any(rs <= s + 0.05 and abs(re - e) < 0.6 for rs, re in regions), (s, e, regions)


def test_grid_same_for_all_presets(case):
    """Dónde cae el golpe no puede depender del preset (golden: Voices y Fakie fallaban con alguno)."""
    from pulso.analysis import PRESETS
    c, y, sr, truth, _ = case
    for name, cfg in PRESETS.items():
        lo, hi = cfg["bpm_range"]
        if not lo <= c.bpm < hi:
            continue
        a = analyze_signal(y, sr, name)
        err = _nearest_err([b["t"] for b in a["beats"]], truth.beats)
        assert np.abs(err).max() < 0.002, f"preset {name}: error máx {np.abs(err).max()*1000:.1f} ms"


def test_kick_attack_silent_in_breaks(case):
    _, y, sr, truth, _ = case
    kr = kick_attack(y, sr)
    for s, e in truth.no_kick:
        inside = kr.times[(kr.times > s + 0.05) & (kr.times < e - 0.05)]
        assert len(inside) == 0, f"inventó {len(inside)} golpes en zona sin bombo"


def test_kick_attack_onset_precision(case):
    _, y, sr, truth, _ = case
    kr = kick_attack(y, sr)
    err = _nearest_err(kr.times, truth.kicks)
    assert np.abs(err).max() < 0.005


def test_deterministic(case):
    _, y, sr, _, a = case
    assert analyze_signal(y, sr)["beats"] == a["beats"]


# ---------------------------------------------------------------- correcciones

@pytest.fixture(scope="module")
def house():
    y, sr, truth = render(CASES[0])
    return analyze_signal(y, sr), truth


def test_shift_moves_one(house):
    a, truth = house
    b = apply_correction(a, "shift", n=1)
    one_a = [x["t"] for x in a["beats"] if x["level"] != "beat"]
    one_b = [x["t"] for x in b["beats"] if x["level"] != "beat"]
    assert abs((one_b[0] - one_a[0]) - a["tempo"]["beat_period_s"]) < 1e-6 or one_b[0] < one_a[0]
    back = apply_correction(b, "shift", n=-1)
    assert [x["level"] for x in back["beats"]] == [x["level"] for x in a["beats"]]


def test_set_one_here(house):
    a, truth = house
    target = truth.downbeats[9] + a["tempo"]["beat_period_s"]  # el usuario dice que el 1 es el "2"
    b = apply_correction(a, "set_one_here", t=target + 0.01)
    one = [x["t"] for x in b["beats"] if x["level"] != "beat"]
    assert np.min(np.abs(np.array(one) - target)) < 0.002
    ph = [x["t"] for x in b["beats"] if x["level"] == "phrase"]
    assert np.min(np.abs(np.array(ph) - target)) < 0.002


def test_double_half_roundtrip(house):
    a, _ = house
    d = apply_correction(a, "double")
    assert abs(d["tempo"]["beat_period_s"] * 2 - a["tempo"]["beat_period_s"]) < 1e-12
    h = apply_correction(d, "half")
    assert abs(h["tempo"]["beat_period_s"] - a["tempo"]["beat_period_s"]) < 1e-12
    ones = lambda z: [round(x["t"], 4) for x in z["beats"] if x["level"] != "beat"]
    phrases = lambda z: [round(x["t"], 4) for x in z["beats"] if x["level"] == "phrase"]
    assert ones(h) == ones(a)
    assert phrases(h) == phrases(a)


def test_nudge_negative_keeps_downbeats(house):
    a, _ = house
    b = apply_correction(a, "nudge", ms=-300)  # empuja el primer beat a negativo
    ones_a = np.array([x["t"] for x in a["beats"] if x["level"] != "beat"])
    ones_b = np.array([x["t"] for x in b["beats"] if x["level"] != "beat"])
    assert np.abs(_nearest_err(ones_b, ones_a[1:5] - 0.3)).max() < 1e-6
    ph_a = np.array([x["t"] for x in a["beats"] if x["level"] == "phrase"])
    ph_b = np.array([x["t"] for x in b["beats"] if x["level"] == "phrase"])
    assert np.abs(_nearest_err(ph_b, ph_a[1:3] - 0.3)).max() < 1e-6


# ---- correcciones sobre una grilla armada a mano (sin audio): se controla cada offset

def _grid(first=0.1, period=0.5, downbeat_offset=0, phrase_offset_bars=0, bpb=4, bpp=8, dur=200.0):
    a = {"tempo": {"beat_period_s": period, "first_beat_s": first, "confidence": 1.0},
         "meter": {"beats_per_bar": bpb, "downbeat_offset": downbeat_offset,
                   "bars_per_phrase": bpp, "phrase_offset_bars": phrase_offset_bars},
         "source": {"duration_s": dur}, "kick_onsets_s": [], "corrections": []}
    return rebuild_beats(a)


def _assert_same_levels(a, b, dt=0.0, min_common=200):
    """Cada beat de `b` que tenga par en `a` (en t − dt) tiene el mismo nivel."""
    ta = np.array([x["t"] for x in a["beats"]])
    la = [x["level"] for x in a["beats"]]
    common = 0
    for x in b["beats"]:
        k = int(np.argmin(np.abs(ta - (x["t"] - dt))))
        if abs(ta[k] - (x["t"] - dt)) < 1e-5:
            assert x["level"] == la[k], f"t={x['t']}: {x['level']} ≠ {la[k]}"
            common += 1
    assert common >= min_common


GRID_CASES = [(d, p) for d in range(4) for p in (0, 3, 7)]


@pytest.mark.parametrize("d,p", GRID_CASES)
@pytest.mark.parametrize("ms", [-300, -1700, 300, 2300])   # cruzan 1 o varios beats, y bordes de compás
def test_nudge_keeps_downbeats_and_phrases(d, p, ms):
    a = _grid(downbeat_offset=d, phrase_offset_bars=p)
    b = apply_correction(a, "nudge", ms=ms)
    assert 0 <= b["tempo"]["first_beat_s"] < b["tempo"]["beat_period_s"]
    _assert_same_levels(a, b, dt=ms / 1000)


@pytest.mark.parametrize("d,p", GRID_CASES)
def test_shift_four_times_is_identity(d, p):
    a = _grid(downbeat_offset=d, phrase_offset_bars=p)
    b = a
    for _ in range(4):
        b = apply_correction(b, "shift", n=1)
    assert b["meter"] == a["meter"]
    assert [(x["t"], x["level"]) for x in b["beats"]] == [(x["t"], x["level"]) for x in a["beats"]]


@pytest.mark.parametrize("first", [0.1, 0.4])            # 0.4 ≥ period/2: al duplicar se normaliza
@pytest.mark.parametrize("d,p", GRID_CASES)
def test_double_half_roundtrip_exact(first, d, p):
    a = _grid(first=first, downbeat_offset=d, phrase_offset_bars=p)
    dbl = apply_correction(a, "double")
    # double conserva los "1" y las frases originales (se agregan downbeats en el medio, no frases)
    ones = lambda z: {round(x["t"], 5) for x in z["beats"] if x["level"] != "beat"}
    phr = lambda z: {round(x["t"], 5) for x in z["beats"] if x["level"] == "phrase"}
    assert ones(a) <= ones(dbl)
    assert phr(dbl) == phr(a)
    h = apply_correction(dbl, "half")
    assert [(round(x["t"], 5), x["level"]) for x in h["beats"]] == \
           [(round(x["t"], 5), x["level"]) for x in a["beats"]]


def test_density(house):
    a, _ = house
    n = len(a["beats"])
    assert len(filter_density(a, "beat")) == n
    assert abs(len(filter_density(a, "bar")) - n / 4) <= 1
    assert all(b["level"] == "phrase" for b in filter_density(a, "phrase"))


# ---------------------------------------------------------------- tiempo de Premiere

def test_parse_fps():
    assert parse_fps("23.976") == Fraction(24000, 1001)
    assert parse_fps("24000/1001") == Fraction(24000, 1001)
    assert parse_fps(25) == Fraction(25)


def test_snap_previous_never_late():
    fps = Fraction(25)
    for t in np.linspace(0, 10, 997):
        n, tf = snap_to_frame(float(t), fps, "previous")
        assert tf <= t + 0.0005 + 1e-12 and t - tf < FRAME_25


def test_snap_previous_tolerance():
    fps = Fraction(24)
    edge = 101 / 24
    assert snap_to_frame(edge - 0.0003, fps, "previous")[0] == 101   # ruido: no cae un frame atrás
    assert snap_to_frame(edge - 0.002, fps, "previous")[0] == 100


def test_snap_exact_frame_boundary():
    fps = Fraction(30000, 1001)
    t = float(Fraction(300) / fps)  # exactamente el frame 300
    assert snap_to_frame(t, fps, "previous")[0] == 300


def test_ticks():
    assert seconds_to_ticks(1.0) == 254_016_000_000
    assert seconds_to_ticks(1 / 25) == 10_160_640_000


def test_with_frames(house):
    a, _ = house
    b = with_frames(a, "25", "previous")
    for x in b["beats"][:20]:
        assert x["frame"] == int(np.floor(x["t"] * 25 + 0.0005 * 25))


# ---------------------------------------------------------------- click y marcadores

def test_click_starts_on_sample():
    sr = 48000
    clicks = render_clicks([{"t": 1.0, "level": "downbeat", "has_kick": True}], 2.0, sr)
    nz = np.flatnonzero(np.abs(clicks) > 1e-6)
    assert abs(nz[0] - sr) <= 1


def test_timecode():
    assert timecode_to_seconds("00:00:01:00", Fraction(25)) == 1.0
    assert abs(timecode_to_seconds("00:00:01:12", Fraction(25)) - 1.48) < 1e-9
    # drop-frame 29.97: 00:01:00;02 es el frame 1800
    assert abs(timecode_to_seconds("00:01:00;02", Fraction(30000, 1001)) - 1800 * 1001 / 30000) < 1e-9


def test_read_premiere_style_csv(tmp_path):
    text = "Marker Name\tDescription\tIn\tOut\tDuration\tMarker Type\n1\t\t00:00:02:05\t00:00:02:05\t00:00:00:00\tComment\n\t\t00:00:01:00\t00:00:01:00\t00:00:00:00\tComment\n"
    p = tmp_path / "m.csv"
    p.write_bytes(text.encode("utf-16"))
    ms = read_markers(p, "25")
    assert [round(m.t, 3) for m in ms] == [1.0, 2.2]
    assert ms[1].label == "1"


def test_read_simple_csv(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("time_s,label\n0.5,1\n1.0,b\n")
    ms = read_markers(p)
    assert [(m.t, m.label) for m in ms] == [(0.5, "1"), (1.0, "b")]


# ---------------------------------------------------------------- benchmark con meta.json real

@pytest.mark.parametrize("fps", ["24000/1001", 25, "25"])
def test_evaluate_accepts_fraction_fps(fps):
    from pulso.metrics import evaluate
    ref = np.arange(20) * 0.5
    m = evaluate(ref + 0.020, ref, fps=fps)     # 20 ms tarde: dentro de 1 frame a 23,976 y a 25
    assert m["pct_1fr"] == 100.0
    m = evaluate(ref + 0.045, ref, fps=fps)     # 45 ms: más de 1 frame (41,7 / 40 ms)
    assert m["pct_1fr"] == 0.0


def test_benchmark_reads_meta_preset_and_fps(tmp_path):
    import importlib.util
    import json
    import soundfile as sf
    from pathlib import Path
    script = Path(__file__).resolve().parents[1] / "scripts" / "benchmark_beats.py"
    spec = importlib.util.spec_from_file_location("benchmark_beats", script)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)

    y, sr, truth = render(CASES[0])
    d = tmp_path / "tema"
    d.mkdir()
    sf.write(d / "audio.wav", y, sr)
    (d / "markers.csv").write_text("time_s,label\n" + "".join(f"{t:.6f},\n" for t in truth.beats[:64]))
    (d / "meta.json").write_text(json.dumps({"fps": "30000/1001", "preset": "hiphop"}))
    rows, (_, _, _, _, a) = bench.run_track(d)
    assert a["preset"] == "hiphop"
    assert a["meter"]["bars_per_phrase"] == 4          # el de hiphop, no el de auto (8)
    grid = next(r for r in rows if r["detector"] == "kick_grid")
    assert grid["pct_1fr"] == 100.0


# ---------------------------------------------------------------- tarea 001, bloque D

def _write_wav(path, y, sr):
    import soundfile as sf
    sf.write(path, y, sr)
    return path


def test_cache_key_includes_encoder_offset_and_long_analysis_id(tmp_path, monkeypatch):
    from pulso import audio_io
    from pulso.analysis import analyze_file
    y, sr, _ = render(CASES[0])
    p = _write_wav(tmp_path / "a.wav", y, sr)
    a = analyze_file(str(p))
    monkeypatch.setitem(audio_io.ENCODER_OFFSET_S, ".wav", 0.010)
    b = analyze_file(str(p))
    assert a["cache_key"] != b["cache_key"]
    assert len(a["analysis_id"]) == 12 and a["analysis_id"] != b["analysis_id"]


def test_no_grid_still_reports_duration_and_summary():
    sr = 48000
    a = analyze_signal(np.zeros(sr * 5, np.float32), sr)
    assert a["tempo"] is None and a["beats"] == []
    assert a["source"]["duration_s"] == 5.0
    assert "No encontré suficientes golpes de bombo" in a["summary_text"]


def test_click_track_does_not_import_soundfile(tmp_path):
    import subprocess
    import sys
    import wave
    code = ("import sys, pulso.click_track as c; "
            f"c.write_click_track({str(tmp_path / 'c.wav')!r}, "
            "[{'t': 0.5, 'level': 'phrase', 'has_kick': True}], 1.0); "
            "print('soundfile' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"            # soundfile es solo-dev
    with wave.open(str(tmp_path / "c.wav")) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 3, 48000)
        raw = np.frombuffer(w.readframes(w.getnframes()), np.uint8).reshape(-1, 3)
    pcm = (raw[:, 0].astype(np.int32) | (raw[:, 1].astype(np.int32) << 8)
           | (raw[:, 2].astype(np.int32) << 16))
    pcm = np.where(pcm >= 1 << 23, pcm - (1 << 24), pcm) / float((1 << 23) - 1)
    ref = render_clicks([{"t": 0.5, "level": "phrase", "has_kick": True}], 1.0, 48000)
    assert len(pcm) == len(ref)
    assert np.abs(pcm - ref).max() < 2 / (1 << 23)
    assert np.flatnonzero(np.abs(pcm) > 1e-6)[0] == np.flatnonzero(np.abs(ref) > 1e-6)[0]   # mismo sample de inicio


def test_read_tab_csv_with_commas_in_comments(tmp_path):
    head = "Marker Name\tDescription\tIn\tOut\tDuration\tMarker Type\n"
    rows = "".join(f"{i}\tbombo, clap, hat, voz, fx, riser, sub, pad, vox, crash, tom\t00:00:{i:02d}:00\t00:00:{i:02d}:00\t00:00:00:00\tComment\n"
                   for i in range(1, 40))
    p = tmp_path / "m.csv"
    p.write_bytes((head + rows).encode("utf-16"))
    ms = read_markers(p, "25")
    assert [m.t for m in ms] == [float(i) for i in range(1, 40)]


def test_frame_to_ticks_exact_2997_at_3h():
    from pulso.analysis import TICKS_PER_SECOND, frame_to_ticks
    fr = Fraction(30000, 1001)
    per_frame = Fraction(TICKS_PER_SECOND) / fr
    assert per_frame.denominator == 1                 # 8.475.667.200 ticks por frame, exacto
    n0 = int(3 * 3600 * fr)
    for n in range(n0, n0 + 500):
        assert frame_to_ticks(n, fr) == n * per_frame.numerator
    # with_frames usa la conversión exacta cuando alinea a frame
    a = {"beats": [{"t": float(Fraction(n) / fr) + 0.003, "level": "beat"} for n in range(n0, n0 + 500)]}
    a = with_frames(a, "30000/1001", "previous")
    assert all(b["ticks"] == b["frame"] * per_frame.numerator for b in a["beats"])


def test_encoder_offset_moves_kicks_with_grid(tmp_path, monkeypatch):
    """Si se compensa el desfase del encoder, los bombos se corren junto con la grilla (si no, has_kick da todo False)."""
    from pulso import audio_io
    from pulso.analysis import analyze_file
    y, sr, _ = render(CASES[0])
    p = _write_wav(tmp_path / "a.wav", y, sr)
    a = analyze_file(str(p))
    monkeypatch.setitem(audio_io.ENCODER_OFFSET_S, ".wav", 0.050)
    b = analyze_file(str(p))
    assert sum(x["has_kick"] for x in b["beats"]) == sum(x["has_kick"] for x in a["beats"])
    assert [(r["start_s"], r["end_s"]) for r in b["regions"]] == \
           [(round(r["start_s"] + 0.05, 3), round(r["end_s"] + 0.05, 3)) for r in a["regions"]]


# ---------------------------------------------------------------- marcas de Premiere (alineadas al inicio del frame)

def test_markers_from_timecode_are_frame_quantized(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("Marker Name,Description,In,Out,Duration,Marker Type\n1,,00:00:01:05,00:00:01:05,00:00:00:00,Comment\n")
    assert read_markers(p, "25")[0].frame_quantized
    q = tmp_path / "s.csv"
    q.write_text("time_s,label\n1.2,1\n")
    assert not read_markers(q)[0].frame_quantized


def test_evaluate_frame_quantized_refs():
    from pulso.metrics import evaluate
    rng = np.random.default_rng(3)
    attacks = np.sort(rng.uniform(0, 60, 120)) + np.arange(120) * 0.5        # golpes reales, sub-frame
    pos = (attacks * 25) % 1.0                                               # fuera de la franja de tolerancia
    attacks = attacks - np.where(pos > 1 - 0.0005 * 25, 0.002, 0.0)          # de 0,5 ms de `previous` (§5)
    exact = np.floor(attacks * 25) / 25                                      # marcas en el frame del golpe
    early = exact - 1 / 25                                                   # marcas un frame antes
    m = evaluate(attacks, exact, fps="25", ref_frame_quantized=True)
    assert m["pct_frame"] == 100.0 and m["pct_1fr"] == 100.0
    assert abs(m["bias_ms"]) < 5                                             # se mide contra el centro del frame
    m = evaluate(attacks, early, fps="25", ref_frame_quantized=True)
    assert m["pct_frame"] == 0.0 and m["pct_1fr"] == 100.0                   # un frame de diferencia es ±1
    late = attacks + 0.030                                                   # detector 30 ms tarde
    m = evaluate(late, exact, fps="25", ref_frame_quantized=True)
    assert 10 < m["pct_frame"] < 45                                          # solo ~25 % sigue en el frame correcto
    m = evaluate(attacks, attacks, fps="25")                                 # sin cuantizar: como siempre
    assert np.isnan(m["pct_frame"]) and m["pct_1fr"] == 100.0


# ---------------------------------------------------------------- tarea 004: lectura de audio sin soundfile

@pytest.mark.parametrize("fmt,subtype,ext", [
    ("WAV", "PCM_16", "wav"), ("WAV", "PCM_24", "wav"), ("WAV", "PCM_32", "wav"), ("WAV", "FLOAT", "wav"),
    ("WAV", "DOUBLE", "wav"), ("WAV", "PCM_U8", "wav"), ("WAVEX", "PCM_24", "wav"), ("WAVEX", "FLOAT", "wav"),
    ("AIFF", "PCM_24", "aiff"), ("FLAC", "PCM_24", "flac"), ("WAV", "IMA_ADPCM", "wav"),
])
def test_load_audio_matches_soundfile(tmp_path, fmt, subtype, ext):
    """El lector propio (y afconvert para el resto) da exactamente las mismas muestras que soundfile."""
    sf = pytest.importorskip("soundfile")
    if ext != "wav" or subtype == "IMA_ADPCM":
        if sys.platform != "darwin":
            pytest.skip("AIFF/FLAC/códecs se decodifican con afconvert (macOS)")
    from pulso.audio_io import load_audio
    rng = np.random.default_rng(3)
    x = np.clip(rng.standard_normal((44100, 2)) * 0.3, -1, 1)
    x[:4] = [[1, -1], [-1, 1], [1, 1], [-1, -1]]          # extremos de escala
    p = tmp_path / f"t.{ext}"
    sf.write(p, x, 44100, format=fmt, subtype=subtype)
    ref, sr_ref = sf.read(p, dtype="float32", always_2d=True)
    y, sr = load_audio(p, mono=False)
    assert sr == sr_ref and np.array_equal(y, ref)
    ym, _ = load_audio(p)
    assert np.array_equal(ym, ref.mean(axis=1))


def _riff(chunks: list[tuple[bytes, bytes]], riff_size: int | None = None) -> bytes:
    body = b"WAVE" + b"".join(cid + len(d).to_bytes(4, "little") + d + (b"\0" if len(d) & 1 else b"") for cid, d in chunks)
    return b"RIFF" + (riff_size if riff_size is not None else len(body)).to_bytes(4, "little") + body


def _fmt(tag=1, ch=1, sr=48000, bits=16):
    return (tag.to_bytes(2, "little") + ch.to_bytes(2, "little") + sr.to_bytes(4, "little")
            + (sr * ch * bits // 8).to_bytes(4, "little") + (ch * bits // 8).to_bytes(2, "little") + bits.to_bytes(2, "little"))


def test_read_wav_skips_odd_chunks_and_handles_open_data_size(tmp_path):
    from pulso.audio_io import read_wav
    pcm = np.array([0, 16384, -32768, 32767], "<i2").tobytes()
    # bloque desconocido de tamaño impar (con byte de relleno) antes de fmt y data
    p = tmp_path / "a.wav"
    p.write_bytes(_riff([(b"LIST", b"abc"), (b"fmt ", _fmt()), (b"data", pcm)]))
    y, sr = read_wav(p)
    assert sr == 48000 and np.array_equal(y[:, 0], np.array([0, 0.5, -1, 32767 / 32768], np.float32))
    # grabación interrumpida: tamaño de data 0xFFFFFFFF → se lee hasta el final
    raw = bytearray(_riff([(b"fmt ", _fmt()), (b"data", pcm)]))
    i = raw.index(b"data") + 4
    raw[i:i + 4] = (0xFFFFFFFF).to_bytes(4, "little")
    p.write_bytes(bytes(raw))
    assert len(read_wav(p)[0]) == 4


def test_read_wav_rejects_what_it_cannot_read(tmp_path):
    from pulso.audio_io import UnsupportedWav, read_wav
    p = tmp_path / "b.wav"
    p.write_bytes(b"not a wav at all")
    with pytest.raises(UnsupportedWav):
        read_wav(p)
    p.write_bytes(_riff([(b"fmt ", _fmt(tag=0x0055)), (b"data", b"\0" * 8)]))   # MP3 dentro de WAV
    with pytest.raises(UnsupportedWav):
        read_wav(p)


def test_product_code_never_imports_solo_dev_packages():
    """CLAUDE.md §1: nada solo-dev (soundfile, librosa, matplotlib) se importa desde src/pulso."""
    import subprocess
    code = ("import sys, pkgutil, importlib, pulso\n"
            "for m in pkgutil.walk_packages(pulso.__path__, 'pulso.'): importlib.import_module(m.name)\n"
            "bad = [m for m in ('soundfile', 'librosa', 'matplotlib', 'soxr') if m in sys.modules]\n"
            "print(','.join(bad))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.strip()
    assert out == "", f"código de producto importa paquetes solo-dev: {out}"
