"""
BandLab Local — Procedural Music Theory Composer for Production Workshop (:5174).
Generates real, playable multi-track WorkshopProject JSON (Drums, Bass, Chords, Pad/Lead)
in any requested key, tempo (BPM), and style (Worship, Hip-Hop/Soul, Lo-Fi, OPM Acoustic, Rock, Funk, Reggae).
"""
from __future__ import annotations

import re
import uuid
from typing import Any

NOTE_TO_SEMI = {
    "C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4,
    "F": 5, "F#": 6, "GB": 6, "G": 7, "G#": 8, "AB": 8, "A": 9,
    "A#": 10, "BB": 10, "B": 11,
}
SEMI_TO_NOTE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

DEFAULT_TRACK_FX = {
    "bypass": False,
    "eqLow": 0, "eqMid": 0, "eqHigh": 0,
    "filterFreq": 14000, "filterQ": 1,
    "distortion": 0, "chorus": 0,
    "reverb": 0.16, "delay": 0.08, "delayTime": "8n",
}

DEFAULT_MASTER_FX = {
    "compressorThreshold": -14,
    "compressorRatio": 3,
    "limiterThreshold": -1,
    "masterVolume": 0.9,
}

EMPTY_DRUMS = {
    "kick": [0] * 16,
    "snare": [0] * 16,
    "clap": [0] * 16,
    "hihat-closed": [0] * 16,
    "hihat-open": [0] * 16,
    "tom": [0] * 16,
    "rim": [0] * 16,
    "crash": [0] * 16,
}


def midi_to_name(midi: int) -> str:
    midi = max(24, min(96, midi))
    return f"{SEMI_TO_NOTE[midi % 12]}{(midi // 12) - 1}"


def build_chord_notes(root_midi: int, quality: str = "maj") -> list[int]:
    if quality == "min":
        return [root_midi, root_midi + 3, root_midi + 7]
    if quality == "min7":
        return [root_midi, root_midi + 3, root_midi + 7, root_midi + 10]
    if quality == "maj7":
        return [root_midi, root_midi + 4, root_midi + 7, root_midi + 11]
    if quality == "sus2":
        return [root_midi, root_midi + 2, root_midi + 7]
    return [root_midi, root_midi + 4, root_midi + 7]


def _extract_key_and_bpm(prompt: str, default_key: str, default_bpm: int) -> tuple[str, int]:
    p = prompt.lower()
    bpm = default_bpm
    m_bpm = re.search(r"(\d{2,3})\s*bpm|tempo\s*(?:to|sa|ng)?\s*(\d{2,3})", p)
    if m_bpm:
        val = int(m_bpm.group(1) or m_bpm.group(2))
        bpm = max(55, min(190, val))

    key = default_key
    m_key = re.search(r"\b(?:in|key\s*of|sa)\s+([a-g][#b]?)\s*(?:major|minor|maj|min|m)?\b", p)
    if m_key:
        cand = m_key.group(1).upper()
        if cand in NOTE_TO_SEMI:
            key = cand
    return key, bpm


def _make_track(
    name: str,
    instrument_id: str,
    color: str,
    volume: float = 0.85,
    pan: float = 0.0,
    notes: list[dict[str, Any]] | None = None,
    drum_pattern: dict[str, list[int]] | None = None,
    fx_patch: dict[str, Any] | None = None,
) -> dict[str, Any]:
    drums = {k: list(v) for k, v in EMPTY_DRUMS.items()}
    if drum_pattern:
        for k, v in drum_pattern.items():
            if k in drums and len(v) == 16:
                drums[k] = list(v)
    fx = dict(DEFAULT_TRACK_FX)
    if fx_patch:
        fx.update(fx_patch)
    return {
        "id": f"ai-{uuid.uuid4().hex[:8]}",
        "name": name,
        "instrumentId": instrument_id,
        "color": color,
        "volume": volume,
        "pan": pan,
        "muted": False,
        "solo": False,
        "notes": notes or [],
        "drumPattern": drums,
        "fx": fx,
    }


def _gen_progression_notes(
    root_semi: int,
    chords: list[tuple[int, str]],
    octave: int = 4,
    rhythm: str = "pad",
) -> list[dict[str, Any]]:
    """Generate 2-bar (32-step) chord notes for a 4-chord progression (8 steps per chord)."""
    notes: list[dict[str, Any]] = []
    base = 12 * (octave + 1) + root_semi
    for idx, (offset, qual) in enumerate(chords):
        step = idx * 8
        tones = build_chord_notes(base + offset, qual)
        if rhythm == "pad":
            for t in tones:
                notes.append({"id": f"n-{step}-{t}", "note": midi_to_name(t), "step": step, "durationSteps": 8, "velocity": 0.72})
        elif rhythm == "stabs":
            for hit in (step, step + 3, step + 6):
                for t in tones:
                    notes.append({"id": f"n-{hit}-{t}", "note": midi_to_name(t), "step": hit, "durationSteps": 2, "velocity": 0.78})
        elif rhythm == "worship":
            for hit, dur, vel in ((step, 4, 0.8), (step + 4, 4, 0.72)):
                for t in tones:
                    notes.append({"id": f"n-{hit}-{t}", "note": midi_to_name(t), "step": hit, "durationSteps": dur, "velocity": vel})
        elif rhythm == "arp":
            for s in range(8):
                t = tones[s % len(tones)] + (12 if s >= 4 and s % 2 == 1 else 0)
                notes.append({"id": f"n-{step+s}-{t}", "note": midi_to_name(t), "step": step + s, "durationSteps": 2, "velocity": 0.7})
    return notes


def _gen_bass_notes(root_semi: int, chords: list[tuple[int, str]], groove: str = "straight") -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    base = 12 * 3 + root_semi  # octave 2
    for idx, (offset, _) in enumerate(chords):
        step = idx * 8
        r = base + offset
        if groove == "straight":
            for s in (step, step + 4):
                notes.append({"id": f"b-{s}-{r}", "note": midi_to_name(r), "step": s, "durationSteps": 4, "velocity": 0.85})
        elif groove == "hiphop":
            for s, d, n in ((step, 3, r), (step + 3, 2, r), (step + 6, 2, r + 7)):
                notes.append({"id": f"b-{s}-{n}", "note": midi_to_name(n), "step": s, "durationSteps": d, "velocity": 0.88})
        elif groove == "funk":
            for s, d, n in ((step, 2, r), (step + 2, 1, r + 12), (step + 4, 2, r + 7), (step + 7, 1, r + 10)):
                notes.append({"id": f"b-{s}-{n}", "note": midi_to_name(n), "step": s, "durationSteps": d, "velocity": 0.86})
    return notes


def compose_workshop_project(prompt: str) -> tuple[dict[str, Any], str]:
    """Compose a complete, playable WorkshopProject from a Taglish/English prompt."""
    p = prompt.lower()

    if any(k in p for k in ("worship", "soaking", "praise", "church", "hillsong", "bethel", "elevation")):
        is_upbeat = any(k in p for k in ("upbeat", "praise", "fast", "opener", "planetshakers"))
        key, bpm = _extract_key_and_bpm(prompt, "G", 128 if is_upbeat else 74)
        semi = NOTE_TO_SEMI[key]
        chords = [(0, "maj"), (7, "maj"), (9, "min7"), (5, "maj7")]  # I - V - vi - IV
        drums = {
            "kick":         [1,0,0,0, 1,0,0,0, 1,0,0,0, 1,0,1,0] if is_upbeat else [1,0,0,0, 0,0,1,0, 1,0,0,0, 0,0,0,0],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0] if is_upbeat else [0,0,0,0, 0,0,0,0, 1,0,0,0, 0,0,0,0],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
            "crash":        [1,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,0],
            "rim":          [0,0,0,0, 0,0,0,0, 1,0,0,0, 0,0,0,0] if not is_upbeat else [0]*16,
        }
        style_name = f"AI {'Upbeat Praise' if is_upbeat else 'Worship Soaking'} ({key} Major)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Worship Drums", "drum_acoustic", "#f97316", 0.85, 0, drum_pattern=drums, fx_patch={"reverb": 0.25}),
                _make_track("Grand Piano", "acoustic_grand_piano", "#78adf5", 0.88, -0.1, notes=_gen_progression_notes(semi, chords, 4, "worship"), fx_patch={"reverb": 0.42}),
                _make_track("Warm Worship Pad", "pad_2_warm", "#c026d3", 0.65, 0.15, notes=_gen_progression_notes(semi, chords, 4, "pad"), fx_patch={"reverb": 0.65, "chorus": 0.35}),
                _make_track("Electric Bass", "electric_bass_finger", "#56c9b3", 0.9, 0, notes=_gen_bass_notes(semi, chords, "straight"), fx_patch={"reverb": 0.05}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (I–V–vi–IV in {key} Major: Drums + Grand Piano + Warm Pad + Bass)!"

    if any(k in p for k in ("hiphop", "hip-hop", "hip hop", "where is the love", "boom bap", "rap", "soul", "rnb", "r&b")):
        key, bpm = _extract_key_and_bpm(prompt, "F", 94)
        semi = NOTE_TO_SEMI[key]
        chords = [(0, "maj7"), (7, "maj"), (9, "min7"), (5, "maj7")]
        drums = {
            "kick":         [1,0,0,0, 0,0,0,1, 0,0,1,0, 0,0,0,0],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,1],
            "clap":         [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
        }
        style_name = f"AI Soul Hip-Hop ({key} Major)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Boom-Bap 808", "drum_tr808", "#f6a66a", 0.92, 0, drum_pattern=drums, fx_patch={"reverb": 0.12}),
                _make_track("Soul Rhodes", "electric_piano_1", "#818cf8", 0.85, -0.15, notes=_gen_progression_notes(semi, chords, 4, "stabs"), fx_patch={"reverb": 0.32, "chorus": 0.28}),
                _make_track("Soul Strings", "string_ensemble_1", "#c084fc", 0.62, 0.2, notes=_gen_progression_notes(semi, chords, 4, "pad"), fx_patch={"reverb": 0.45}),
                _make_track("Deep 808 Bass", "synth_bass_2", "#6ee7b7", 0.9, 0, notes=_gen_bass_notes(semi, chords, "hiphop"), fx_patch={"reverb": 0.02}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (Boom-Bap 808 + Soul Rhodes + Strings + Deep Bass)!"

    if any(k in p for k in ("lofi", "lo-fi", "chill", "jazz", "neo soul", "study")):
        key, bpm = _extract_key_and_bpm(prompt, "C", 80)
        semi = NOTE_TO_SEMI[key]
        chords = [(2, "min7"), (7, "maj7"), (0, "maj7"), (9, "min7")]  # ii7 - V - Imaj7 - vi7
        drums = {
            "kick":         [1,0,0,0, 0,0,0,0, 0,0,1,0, 0,0,0,0],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
        }
        style_name = f"AI Lo-Fi Chill ({key} Major)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Lo-Fi Vintage Kit", "drum_linndrum", "#fb923c", 0.82, 0, drum_pattern=drums, fx_patch={"filterFreq": 6500, "reverb": 0.22}),
                _make_track("Dusty Rhodes", "electric_piano_1", "#818cf8", 0.86, -0.1, notes=_gen_progression_notes(semi, chords, 4, "pad"), fx_patch={"filterFreq": 5200, "reverb": 0.4, "chorus": 0.35}),
                _make_track("Chill Acoustic Arp", "acoustic_guitar_nylon", "#ed83a7", 0.72, 0.2, notes=_gen_progression_notes(semi, chords, 4, "arp"), fx_patch={"reverb": 0.35, "delay": 0.25}),
                _make_track("Warm Bass", "electric_bass_finger", "#56c9b3", 0.86, 0, notes=_gen_bass_notes(semi, chords, "hiphop"), fx_patch={"filterFreq": 3000}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (ii7–V–Imaj7–vi7 Lo-Fi Kit + Dusty Rhodes + Arp + Bass)!"

    # Default: OPM Acoustic / Pop Rock / Funk Groove
    is_funk = any(k in p for k in ("funk", "groove", "disco", "bruno"))
    is_rock = any(k in p for k in ("rock", "pop", "band", "punk"))
    key, bpm = _extract_key_and_bpm(prompt, "D", 112 if is_funk else (124 if is_rock else 98))
    semi = NOTE_TO_SEMI[key]
    chords = [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")]
    drums = {
        "kick":         [1,0,0,0, 0,0,1,0, 1,0,1,0, 0,0,0,0],
        "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
        "hihat-closed": [1,1,1,1, 1,1,1,1, 1,1,1,1, 1,1,1,1] if is_funk else [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
        "hihat-open":   [0,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,1,0],
    }
    label = "Funk Groove" if is_funk else ("Pop Rock" if is_rock else "OPM Acoustic")
    style_name = f"AI {label} ({key} Major)"
    project = {
        "name": style_name,
        "bpm": bpm,
        "bars": 2,
        "tracks": [
            _make_track("Live Kit", "drum_acoustic", "#f97316", 0.88, 0, drum_pattern=drums),
            _make_track("Funk/Rock Guitar" if (is_funk or is_rock) else "Steel Acoustic", "overdriven_guitar" if is_rock else ("electric_guitar_clean" if is_funk else "acoustic_guitar_steel"), "#fb7185", 0.84, -0.15, notes=_gen_progression_notes(semi, chords, 4, "stabs" if is_funk else "arp"), fx_patch={"reverb": 0.26, "delay": 0.14}),
            _make_track("Grand Piano", "acoustic_grand_piano", "#78adf5", 0.78, 0.15, notes=_gen_progression_notes(semi, chords, 4, "worship"), fx_patch={"reverb": 0.3}),
            _make_track("Slap Bass" if is_funk else "Finger Bass", "slap_bass_1" if is_funk else "electric_bass_finger", "#56c9b3", 0.9, 0, notes=_gen_bass_notes(semi, chords, "funk" if is_funk else "straight")),
        ],
        "masterFx": DEFAULT_MASTER_FX,
    }
    return project, f"Composed **{style_name}** at **{bpm} BPM** ({label} full band arrangement in {key} Major)!"
