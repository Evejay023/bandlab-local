"""
BandLab Local — AI-Directed Procedural Music Theory Composer for Production Workshop (:5174).
Combines Google Gemma 3 4B (local RTX 4050 creative direction) with real music theory
(Major, Minor, Diminished/Tritone Horror, Phrygian, Dorian, Jazz 7ths, Cinematic, Trap, Worship,
Hip-Hop, Lo-Fi, Funk, Rock, OPM) to generate playable multi-track WorkshopProject JSON!
"""
from __future__ import annotations

import json
import re
import uuid
from typing import Any

from providers import chat_with_free_providers, get_provider_status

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

VALID_INSTRUMENTS = {
    "acoustic_grand_piano", "bright_acoustic_piano", "electric_piano_1", "electric_piano_2",
    "clavinet", "harpsichord", "drawbar_organ", "rock_organ", "church_organ",
    "drum_tr808", "drum_linndrum", "drum_cr78", "drum_acoustic",
    "electric_bass_finger", "electric_bass_pick", "acoustic_bass", "fretless_bass",
    "slap_bass_1", "synth_bass_1", "synth_bass_2",
    "acoustic_guitar_nylon", "acoustic_guitar_steel", "electric_guitar_jazz",
    "electric_guitar_clean", "electric_guitar_muted", "overdriven_guitar", "distortion_guitar",
    "string_ensemble_1", "violin", "viola", "cello", "pizzicato_strings", "orchestral_harp", "choir_aahs",
    "trumpet", "trombone", "french_horn", "brass_section", "tuba",
    "alto_sax", "tenor_sax", "flute", "clarinet", "oboe",
    "lead_1_square", "lead_2_sawtooth", "pad_2_warm",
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
    if quality == "dim":
        return [root_midi, root_midi + 3, root_midi + 6, root_midi + 9]
    if quality == "tritone":
        return [root_midi, root_midi + 1, root_midi + 6, root_midi + 7]
    if quality == "cluster":
        return [root_midi, root_midi + 1, root_midi + 2, root_midi + 6]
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
    if instrument_id not in VALID_INSTRUMENTS:
        instrument_id = "acoustic_grand_piano"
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
    notes: list[dict[str, Any]] = []
    base = 12 * (octave + 1) + root_semi
    for idx, (offset, qual) in enumerate(chords):
        step = idx * 8
        tones = build_chord_notes(base + offset, qual)
        if rhythm == "pad":
            for t in tones:
                notes.append({"id": f"n-{step}-{t}", "note": midi_to_name(t), "step": step, "durationSteps": 8, "velocity": 0.76})
        elif rhythm == "horror_pulse":
            # Creepy pulsing dissonance + sudden dissonant stabs
            for s in (step, step + 2, step + 4, step + 6, step + 7):
                vel = 0.92 if s in (step, step + 7) else 0.58
                for t in tones:
                    notes.append({"id": f"n-{s}-{t}", "note": midi_to_name(t), "step": s, "durationSteps": 1, "velocity": vel})
        elif rhythm == "horror_screech":
            # High-register eerie sustained tritone & chromatic crawl
            for i, s in enumerate((step, step + 3, step + 6)):
                t = tones[i % len(tones)] + 12
                notes.append({"id": f"n-{s}-{t}", "note": midi_to_name(t), "step": s, "durationSteps": 3, "velocity": 0.85})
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
                notes.append({"id": f"n-{step+s}-{t}", "note": midi_to_name(t), "step": step + s, "durationSteps": 2, "velocity": 0.72})
    return notes


def _gen_bass_notes(root_semi: int, chords: list[tuple[int, str]], groove: str = "straight") -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = []
    base = 12 * 3 + root_semi  # octave 2
    for idx, (offset, _) in enumerate(chords):
        step = idx * 8
        r = base + offset
        if groove == "drone":
            notes.append({"id": f"b-{step}-{r}", "note": midi_to_name(r - 12), "step": step, "durationSteps": 8, "velocity": 0.95})
            notes.append({"id": f"b-{step+6}-{r+1}", "note": midi_to_name(r - 11), "step": step + 6, "durationSteps": 2, "velocity": 0.88})
        elif groove == "straight":
            for s in (step, step + 4):
                notes.append({"id": f"b-{s}-{r}", "note": midi_to_name(r), "step": s, "durationSteps": 4, "velocity": 0.85})
        elif groove == "hiphop":
            for s, d, n in ((step, 3, r), (step + 3, 2, r), (step + 6, 2, r + 7)):
                notes.append({"id": f"b-{s}-{n}", "note": midi_to_name(n), "step": s, "durationSteps": d, "velocity": 0.88})
        elif groove == "trap":
            for s, d, n in ((step, 2, r - 12), (step + 3, 2, r - 12), (step + 6, 1, r - 6), (step + 7, 1, r - 11)):
                notes.append({"id": f"b-{s}-{n}", "note": midi_to_name(n), "step": s, "durationSteps": d, "velocity": 0.94})
        elif groove == "funk":
            for s, d, n in ((step, 2, r), (step + 2, 1, r + 12), (step + 4, 2, r + 7), (step + 7, 1, r + 10)):
                notes.append({"id": f"b-{s}-{n}", "note": midi_to_name(n), "step": s, "durationSteps": d, "velocity": 0.86})
    return notes


def _sanitize_cloud_notes(raw_notes: Any, max_steps: int) -> list[dict[str, Any]]:
    """Safely convert cloud-generated [[note, step, dur], ...] into valid WorkshopTrack notes."""
    out: list[dict[str, Any]] = []
    if not isinstance(raw_notes, list):
        return out
    note_re = re.compile(r"^([A-G])(#|b)?([1-7])$")
    flat_map = {"DB": "C#", "EB": "D#", "GB": "F#", "AB": "G#", "BB": "A#"}
    for idx, item in enumerate(raw_notes[:96]):
        try:
            if isinstance(item, list) and len(item) >= 2:
                n_raw, st_raw = str(item[0]).strip().upper(), int(item[1])
                dur_raw = int(item[2]) if len(item) >= 3 else 2
            elif isinstance(item, dict):
                n_raw = str(item.get("note", "")).strip().upper()
                st_raw = int(item.get("step", 0))
                dur_raw = int(item.get("dur", item.get("durationSteps", 2)))
            else:
                continue
            m = note_re.match(n_raw)
            if not m:
                continue
            letter, acc, octv = m.group(1), m.group(2) or "", m.group(3)
            pitch = f"{letter}{acc}"
            if pitch in flat_map:
                pitch = flat_map[pitch]
            if pitch in ("E#", "B#"):
                pitch = "F" if pitch == "E#" else "C"
            step = max(0, min(max_steps - 1, st_raw))
            dur = max(1, min(16, dur_raw))
            out.append({
                "id": f"ai-m-{idx}-{step}",
                "note": f"{pitch}{octv}",
                "step": step,
                "durationSteps": dur,
                "velocity": 0.88,
            })
        except Exception:
            continue
    return out


def _ask_cloud_blueprint(prompt: str) -> tuple[dict[str, Any] | None, str]:
    """Ask any configured Free Cloud AI provider (Groq / Gemini / OpenRouter / NVIDIA / Mistral) for a custom melody + beat JSON."""
    if get_provider_status()["ready_count"] == 0:
        return None, ""
    sys_msg = (
        "You are a master DAW composer for BandLab Local Production Workshop. "
        "Output ONLY valid compact JSON (no markdown fences, no explanation):\n"
        '{"name":"short title","bpm":110,"bars":4,"key":"C","scale":"major|minor|horror|dark|cinematic|trap|lofi|worship|funk|rock",'
        '"reverb":0.35,"delay":0.15,"drum_style":"pop|trap|boombap|rock|worship|lofi|horror|arcade|funk|none",'
        '"lead_inst":"valid_id","pad_inst":"valid_id","bass_inst":"valid_id","drum_kit":"drum_tr808|drum_acoustic|drum_linndrum|drum_cr78",'
        '"melody":[["G4",0,2],["G4",2,2],["A4",4,4],["G4",8,4],["C5",12,4],["B4",16,6]]}\n'
        "CRITICAL RULES:\n"
        "- If the user asks for a recognizable song/melody (e.g. Happy Birthday, Twinkle Twinkle, Jingle Bells, Canon in D, Fur Elise, etc.), "
        "you MUST write its REAL, ACCURATE melody notes in `melody` using 16th-note steps (0 to bars*16-1, note format like C4, F#4, G5, sharps only, no flats).\n"
        "- If the user asks for a mood/genre (e.g. emotional instrumental, anime battle, reggae), compose a real expressive 16-to-32-note melody matching that vibe!\n"
        "- If the user asks for reverb/echo, set reverb to 0.65-0.85.\n"
        "- Valid lead/pad IDs: acoustic_grand_piano, electric_piano_1, church_organ, harpsichord, clavinet, string_ensemble_1, "
        "violin, cello, choir_aahs, brass_section, lead_1_square, lead_2_sawtooth, pad_2_warm, overdriven_guitar, distortion_guitar, "
        "acoustic_guitar_steel, acoustic_guitar_nylon, electric_guitar_clean, flute.\n"
        "- Valid bass IDs: synth_bass_2, synth_bass_1, electric_bass_finger, slap_bass_1, acoustic_bass, tuba."
    )
    try:
        txt, provider_name = chat_with_free_providers(
            sys_msg,
            [{"role": "user", "content": f"Compose real melody + full arrangement JSON for: {prompt}"}],
            max_tokens=700,
            temperature=0.35,
        )
        m = re.search(r"\{[\s\S]*\}", txt)
        if m:
            return json.loads(m.group(0)), provider_name
    except Exception:
        pass
    return None, ""


def compose_workshop_project(prompt: str) -> tuple[dict[str, Any], str]:
    """Compose a complete, playable WorkshopProject matching the user's exact vibe & genre."""
    p = prompt.lower()

    # 1. HORROR / SCARY / THRILLER / DARK / CREEPY / TIP TOE (INSIDIOUS) / SUSPENSE
    if any(k in p for k in ("horro", "horror", "scary", "creepy", "haunted", "thriller", "suspense", "dark", "intense", "evil", "monster", "ghost", "nightmare", "boss fight", "cinematic", "tip toe", "tiptoe", "insidious", "katakot", "multo")):
        is_tiptoe = any(k in p for k in ("tip toe", "tiptoe", "insidious", "doll", "music box", "creepy"))
        is_intense = any(k in p for k in ("intense", "chase", "boss", "action", "epic", "battle"))
        key, bpm = _extract_key_and_bpm(prompt, "C#", 126 if is_intense else (104 if is_tiptoe else 72))
        semi = NOTE_TO_SEMI[key]
        chords = [(0, "dim"), (6, "tritone"), (1, "cluster"), (0, "dim")] if is_tiptoe else [(0, "tritone"), (1, "dim"), (6, "cluster"), (0, "dim")]
        drums = {
            "kick":         [1,0,1,0, 0,0,0,0, 1,0,1,0, 0,0,1,1] if is_intense else [1,0,0,0, 0,0,0,0, 1,0,1,0, 0,0,0,0],
            "tom":          [0,0,0,0, 1,0,0,1, 0,0,0,0, 1,1,1,1] if is_intense else [0,0,0,0, 0,0,0,0, 0,0,0,0, 1,0,0,0],
            "rim":          [0,0,1,0, 0,0,1,0, 0,0,1,0, 0,1,0,1] if is_tiptoe else [0,0,0,1, 0,0,1,0, 0,0,0,1, 0,1,0,0],
            "crash":        [1,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,1],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,1,0] if is_intense else [0]*16,
        }
        style_name = (
            f"AI Creepy Tip-Toe Horror ({key} Dim)" if is_tiptoe
            else f"AI {'Intense Horror Chase' if is_intense else 'Dark Horror Suspense'} ({key} Dim)"
        )
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Heartbeat & Creepy Rim", "drum_tr808", "#e11d48", 0.92, 0, drum_pattern=drums, fx_patch={"reverb": 0.62, "distortion": 0.3}),
                _make_track("Creepy Pizzicato / Harpsichord" if is_tiptoe else "Haunted Church Organ", "harpsichord" if is_tiptoe else "church_organ", "#a855f7", 0.86, -0.2, notes=_gen_progression_notes(semi, chords, 4 if is_tiptoe else 3, "arp" if is_tiptoe else "horror_pulse"), fx_patch={"reverb": 0.78, "delay": 0.34, "chorus": 0.3}),
                _make_track("Screeching Horror Violin", "violin", "#f43f5e", 0.8, 0.25, notes=_gen_progression_notes(semi, chords, 5, "horror_screech"), fx_patch={"reverb": 0.84, "chorus": 0.45, "delay": 0.28}),
                _make_track("Haunted Choir", "choir_aahs", "#6366f1", 0.74, 0.0, notes=_gen_progression_notes(semi, chords, 3, "pad"), fx_patch={"reverb": 0.88, "filterFreq": 3200}),
                _make_track("Abyss Sub Drone", "synth_bass_2", "#fb7185", 0.94, 0, notes=_gen_bass_notes(semi, chords, "drone"), fx_patch={"distortion": 0.35, "filterFreq": 1600}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (Diminished/Tritone Horror: {'Harpsichord' if is_tiptoe else 'Haunted Organ'} + Screeching Violin + Haunted Choir + Heartbeat 808 + Sub Drone)!"

    # 1B. CHIPTUNE / ROBLOX / ARCADE / 8-BIT / FUN GAME (e.g. Raining Tacos!)
    if any(k in p for k in ("roblox", "taco", "tacos", "arcade", "8-bit", "8bit", "chiptune", "game", "mario", "pixel", "retro", "funny", "meme")):
        key, bpm = _extract_key_and_bpm(prompt, "C", 136)
        semi = NOTE_TO_SEMI[key]
        # Bouncy upbeat I - V - vi - IV arcade melody progression
        chords = [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")]
        drums = {
            "kick":         [1,0,0,0, 1,0,0,0, 1,0,0,0, 1,0,1,0],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
            "clap":         [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,1],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
            "hihat-open":   [0,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,1,0],
        }
        style_name = f"AI Arcade / Roblox Chiptune ({key} Major)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("8-Bit Arcade Drums", "drum_cr78", "#f97316", 0.9, 0, drum_pattern=drums, fx_patch={"reverb": 0.1}),
                _make_track("Retro Square Melody", "lead_1_square", "#e879f9", 0.88, -0.1, notes=_gen_progression_notes(semi, chords, 5, "arp"), fx_patch={"reverb": 0.18, "delay": 0.16}),
                _make_track("Bouncy Arcade Chords", "clavinet", "#60a5fa", 0.8, 0.15, notes=_gen_progression_notes(semi, chords, 4, "stabs"), fx_patch={"reverb": 0.14}),
                _make_track("Chiptune Synth Bass", "synth_bass_1", "#34d399", 0.92, 0, notes=_gen_bass_notes(semi, chords, "funk"), fx_patch={"reverb": 0.05}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (Retro Square 8-Bit Lead + Bouncy Clavinet + Chiptune Synth Bass + Arcade Drums)!"

    # 2. WESTERN / COUNTRY / OLD GUITAR / COWBOY / FOLK
    if any(k in p for k in ("western", "cowboy", "country", "spaghetti", "old guitar", "old gruitar", "wild west", "desert", "folk")):
        key, bpm = _extract_key_and_bpm(prompt, "E", 96)
        semi = NOTE_TO_SEMI[key]
        # Classic Ennio Morricone / Wild West minor-modal progression (Em - G - C - B7/Em)
        chords = [(0, "min"), (3, "maj"), (8, "maj"), (7, "maj")]
        drums = {
            "kick":         [1,0,0,0, 0,0,1,0, 1,0,0,0, 0,0,1,0],
            "rim":          [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,1],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
            "tom":          [0,0,0,0, 0,0,0,1, 0,0,0,0, 0,0,1,1],
        }
        style_name = f"AI Old Western Guitar ({key} Minor)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Desert Rim & Kick", "drum_cr78", "#f59e0b", 0.82, 0, drum_pattern=drums, fx_patch={"reverb": 0.45}),
                _make_track("Twangy Old Western Guitar", "electric_guitar_clean", "#fb7185", 0.92, -0.2, notes=_gen_progression_notes(semi, chords, 3, "arp"), fx_patch={"reverb": 0.62, "delay": 0.36, "chorus": 0.25}),
                _make_track("Dusty Nylon Acoustic", "acoustic_guitar_nylon", "#f472b6", 0.84, 0.2, notes=_gen_progression_notes(semi, chords, 3, "stabs"), fx_patch={"reverb": 0.48}),
                _make_track("Upright Country Bass", "acoustic_bass", "#14b8a6", 0.9, 0, notes=_gen_bass_notes(semi, chords, "straight"), fx_patch={"reverb": 0.15}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (Twangy Old Western Guitar + Dusty Nylon Acoustic + Upright Bass + Desert Rim Kit)!"

    # 3. MELODIC EDM / ALAN WALKER (FADED) / FUTURE BASS / ELECTRONIC
    if any(k in p for k in ("alan walker", "faded", "marshmello", "avicii", "chainsmokers", "future bass", "melodic edm", "electro", "electronic", "ncs")):
        key, bpm = _extract_key_and_bpm(prompt, "D#", 90)
        semi = NOTE_TO_SEMI[key]
        # Iconic vi - IV - I - V melodic electro progression (D#m - B - F# - C#)
        chords = [(0, "min"), (8, "maj"), (3, "maj"), (10, "maj")]
        drums = {
            "kick":         [1,0,0,0, 0,0,0,0, 1,0,1,0, 0,0,0,0],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
            "clap":         [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,1],
            "crash":        [1,0,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,0],
        }
        style_name = f"AI Melodic Electro — Faded Vibe ({key} Minor)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Electro House Kit", "drum_tr808", "#38bdf8", 0.92, 0, drum_pattern=drums, fx_patch={"reverb": 0.28}),
                _make_track("Faded Piano Motif", "acoustic_grand_piano", "#78adf5", 0.9, -0.1, notes=_gen_progression_notes(semi, chords, 4, "arp"), fx_patch={"reverb": 0.58, "delay": 0.34}),
                _make_track("Walker Supersaw Lead", "lead_2_sawtooth", "#d946ef", 0.78, 0.15, notes=_gen_progression_notes(semi, chords, 4, "worship"), fx_patch={"reverb": 0.62, "chorus": 0.4, "delay": 0.25}),
                _make_track("Atmospheric Pad", "pad_2_warm", "#818cf8", 0.66, 0, notes=_gen_progression_notes(semi, chords, 4, "pad"), fx_patch={"reverb": 0.72}),
                _make_track("Deep Electro Sub", "synth_bass_2", "#6ee7b7", 0.94, 0, notes=_gen_bass_notes(semi, chords, "straight"), fx_patch={"distortion": 0.15}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (D#m–B–F#–C# Faded Piano Motif + Supersaw Lead + Atmospheric Pad + Electro Kit + Sub Bass)!"

    # 4. TRAP / EDM / PHONK / DRILL / CLUB
    if any(k in p for k in ("trap", "edm", "phonk", "drill", "club", "techno", "house", "synthwave", "cyberpunk")):
        key, bpm = _extract_key_and_bpm(prompt, "F#", 140)
        semi = NOTE_TO_SEMI[key]
        chords = [(0, "min"), (8, "maj"), (10, "maj"), (7, "min")]
        drums = {
            "kick":         [1,0,0,0, 0,0,0,1, 0,0,1,0, 0,0,0,0],
            "snare":        [0,0,0,0, 0,0,0,0, 1,0,0,0, 0,0,0,0],
            "clap":         [0,0,0,0, 0,0,0,0, 1,0,0,0, 0,0,0,0],
            "hihat-closed": [1,1,1,1, 1,1,1,1, 1,1,1,1, 1,1,1,1],
            "hihat-open":   [0,0,0,0, 0,0,1,0, 0,0,0,0, 0,0,1,0],
        }
        style_name = f"AI Dark Trap / EDM ({key} Minor)"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("TR-808 Trap Kit", "drum_tr808", "#f97316", 0.95, 0, drum_pattern=drums, fx_patch={"reverb": 0.14}),
                _make_track("Supersaw Lead", "lead_2_sawtooth", "#d946ef", 0.82, -0.1, notes=_gen_progression_notes(semi, chords, 4, "arp"), fx_patch={"reverb": 0.4, "delay": 0.3, "distortion": 0.15}),
                _make_track("Dark Pad", "pad_2_warm", "#818cf8", 0.65, 0.15, notes=_gen_progression_notes(semi, chords, 4, "pad"), fx_patch={"reverb": 0.55}),
                _make_track("808 Sub Bass", "synth_bass_2", "#6ee7b7", 0.96, 0, notes=_gen_bass_notes(semi, chords, "trap"), fx_patch={"distortion": 0.25}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM** (808 Trap Kit + Supersaw Arp + Dark Pad + Heavy 808 Sub)!"

    # 3. WORSHIP / PRAISE / SOAKING
    if any(k in p for k in ("worship", "soaking", "praise", "church", "hillsong", "bethel", "elevation")):
        is_upbeat = any(k in p for k in ("upbeat", "praise", "fast", "opener", "planetshakers"))
        key, bpm = _extract_key_and_bpm(prompt, "G", 128 if is_upbeat else 74)
        semi = NOTE_TO_SEMI[key]
        chords = [(0, "maj"), (7, "maj"), (9, "min7"), (5, "maj7")]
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

    # 4. HIP-HOP / SOUL / R&B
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

    # 5. LO-FI / CHILL / JAZZ / SAD BALLAD
    if any(k in p for k in ("lofi", "lo-fi", "chill", "jazz", "neo soul", "study", "sad", "ballad", "melancholy")):
        is_sad = any(k in p for k in ("sad", "ballad", "melancholy", "cry", "heartbreak"))
        key, bpm = _extract_key_and_bpm(prompt, "A" if is_sad else "C", 72 if is_sad else 80)
        semi = NOTE_TO_SEMI[key]
        chords = [(0, "min7"), (8, "maj7"), (3, "maj7"), (10, "maj")] if is_sad else [(2, "min7"), (7, "maj7"), (0, "maj7"), (9, "min7")]
        drums = {
            "kick":         [1,0,0,0, 0,0,0,0, 0,0,1,0, 0,0,0,0],
            "snare":        [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0],
            "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0],
        }
        style_name = f"AI {'Sad Piano Ballad' if is_sad else 'Lo-Fi Chill'} ({key} {'Minor' if is_sad else 'Major'})"
        project = {
            "name": style_name,
            "bpm": bpm,
            "bars": 2,
            "tracks": [
                _make_track("Soft Vintage Kit", "drum_linndrum", "#fb923c", 0.78, 0, drum_pattern=drums, fx_patch={"filterFreq": 6500, "reverb": 0.28}),
                _make_track("Emotional Piano" if is_sad else "Dusty Rhodes", "acoustic_grand_piano" if is_sad else "electric_piano_1", "#818cf8", 0.88, -0.1, notes=_gen_progression_notes(semi, chords, 4, "worship" if is_sad else "pad"), fx_patch={"reverb": 0.52, "chorus": 0.25}),
                _make_track("Sad Cello" if is_sad else "Chill Acoustic Arp", "cello" if is_sad else "acoustic_guitar_nylon", "#c084fc", 0.74, 0.2, notes=_gen_progression_notes(semi, chords, 3 if is_sad else 4, "pad" if is_sad else "arp"), fx_patch={"reverb": 0.55}),
                _make_track("Warm Bass", "electric_bass_finger", "#56c9b3", 0.84, 0, notes=_gen_bass_notes(semi, chords, "straight" if is_sad else "hiphop"), fx_patch={"filterFreq": 3000}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"Composed **{style_name}** at **{bpm} BPM**!"

    # 6. CUSTOM CREATIVE REQUEST -> Ask Free Cloud AI (Groq / Gemini / OpenRouter / NVIDIA / Mistral) for REAL MELODY + arrangement!
    bp, cloud_provider = _ask_cloud_blueprint(prompt)
    if bp:
        key, bpm = _extract_key_and_bpm(prompt, str(bp.get("key", "C")).upper() if str(bp.get("key", "")).upper() in NOTE_TO_SEMI else "C", int(bp.get("bpm", 108)))
        bpm = max(55, min(190, bpm))
        bars = 4 if int(bp.get("bars", 4)) >= 3 else 2
        max_steps = bars * 16
        semi = NOTE_TO_SEMI[key]
        scale = str(bp.get("scale", "major")).lower()
        rev = max(0.0, min(0.95, float(bp.get("reverb", 0.35))))
        if any(w in p for w in ("reverb", "reveb", "echo", "hall", "ambient")):
            rev = max(rev, 0.72)
        dly = max(0.0, min(0.75, float(bp.get("delay", 0.16))))

        chords = (
            [(0, "tritone"), (1, "dim"), (6, "cluster"), (0, "dim")] if scale in ("horror", "dark")
            else ([(0, "min"), (8, "maj"), (3, "maj"), (10, "maj")] if scale in ("minor", "cinematic", "trap", "western") else [(0, "maj"), (7, "maj"), (5, "maj"), (0, "maj")])
        )
        dstyle = str(bp.get("drum_style", "pop")).lower()
        drums = (
            EMPTY_DRUMS if dstyle == "none"
            else {"kick": [1,0,0,0, 0,0,0,1, 0,0,1,0, 0,0,0,0], "snare": [0,0,0,0, 0,0,0,0, 1,0,0,0, 0,0,0,0], "hihat-closed": [1,1,1,1, 1,1,1,1, 1,1,1,1, 1,1,1,1]}
            if dstyle == "trap"
            else {"kick": [1,0,0,0, 0,0,1,0, 1,0,0,0, 0,0,0,0], "snare": [0,0,0,0, 1,0,0,0, 0,0,0,0, 1,0,0,0], "hihat-closed": [1,0,1,0, 1,0,1,0, 1,0,1,0, 1,0,1,0]}
        )
        melody_notes = _sanitize_cloud_notes(bp.get("melody"), max_steps)
        if not melody_notes:
            melody_notes = _gen_progression_notes(semi, chords, 4, "arp")
        pad_notes = _gen_progression_notes(semi, chords, 3, "pad")
        bass_notes = _gen_bass_notes(semi, chords, "trap" if dstyle == "trap" else "straight")
        if bars == 4:
            pad_notes = pad_notes + [{**n, "id": n["id"] + "-b2", "step": n["step"] + 32} for n in pad_notes if n["step"] + 32 < max_steps]
            bass_notes = bass_notes + [{**n, "id": n["id"] + "-b2", "step": n["step"] + 32} for n in bass_notes if n["step"] + 32 < max_steps]

        title = str(bp.get("name") or f"Neon AI Track ({key})")[:48]
        lead_id = str(bp.get("lead_inst", "acoustic_grand_piano"))
        pad_id = str(bp.get("pad_inst", "string_ensemble_1"))
        bass_id = str(bp.get("bass_inst", "electric_bass_finger"))
        kit_id = str(bp.get("drum_kit", "drum_acoustic"))
        project = {
            "name": title,
            "bpm": bpm,
            "bars": bars,
            "tracks": [
                _make_track("AI Drum Kit", kit_id, "#f97316", 0.84, 0, drum_pattern=drums, fx_patch={"reverb": min(0.5, rev * 0.6)}),
                _make_track("AI Melody Lead", lead_id, "#a98bff", 0.94, -0.08, notes=melody_notes, fx_patch={"reverb": rev, "delay": dly}),
                _make_track("AI Harmony Pad", pad_id, "#60d4ac", 0.62, 0.14, notes=pad_notes, fx_patch={"reverb": min(0.9, rev + 0.12)}),
                _make_track("AI Bass", bass_id, "#f6c453", 0.86, 0, notes=bass_notes, fx_patch={"reverb": 0.08}),
            ],
            "masterFx": DEFAULT_MASTER_FX,
        }
        return project, f"**{cloud_provider}** composed **{title}** at **{bpm} BPM** ({len(melody_notes)} melody notes · Reverb {int(rev*100)}% · {lead_id} + {pad_id} + {bass_id})!"

    # 7. Fallback: Funk / Pop Rock / OPM Acoustic
    is_funk = any(k in p for k in ("funk", "groove", "disco", "bruno"))
    is_rock = any(k in p for k in ("rock", "pop", "band", "punk", "metal"))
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
