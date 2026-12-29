"""
BandLab Local — High-Accuracy Backend MIR Chord, Key, and Tempo Analyzer.
Uses librosa CQT Chromagram + Tuning Estimation + Bass-Stem Root Locking +
Krumhansl-Schmuckler Key Detection + Beat-Synchronous Viterbi HMM Decoding.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import librosa
import numpy as np

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# Krumhansl-Schmuckler major & minor key profiles
KS_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], dtype=np.float64)
KS_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17], dtype=np.float64)

# 24 clean chord templates (0..11 = Major, 12..23 = Minor)
def _build_chord_templates() -> tuple[np.ndarray, list[tuple[int, str, list[int]]]]:
    templates = []
    meta: list[tuple[int, str, list[int]]] = []
    # Major chords
    for root in range(12):
        v = np.zeros(12, dtype=np.float64)
        v[root] = 1.45
        v[(root + 4) % 12] = 1.10
        v[(root + 7) % 12] = 1.20
        v /= np.linalg.norm(v)
        templates.append(v)
        meta.append((root, "maj", [root, (root + 4) % 12, (root + 7) % 12]))
    # Minor chords
    for root in range(12):
        v = np.zeros(12, dtype=np.float64)
        v[root] = 1.45
        v[(root + 3) % 12] = 1.15
        v[(root + 7) % 12] = 1.20
        v /= np.linalg.norm(v)
        templates.append(v)
        meta.append((root, "min", [root, (root + 3) % 12, (root + 7) % 12]))
    return np.vstack(templates), meta


CHORD_TEMPLATES, CHORD_META = _build_chord_templates()


def _format_chord(root: int, qual: str) -> str:
    n = NOTE_NAMES[root % 12]
    return f"{n}m" if qual == "min" else n


def _diatonic_chord_indices(key_root: int, key_mode: str) -> set[int]:
    """Return the 6 primary diatonic chord indices (0..11 maj, 12..23 min) for a key."""
    if key_mode == "Major":
        # I, ii, iii, IV, V, vi
        return {
            key_root % 12,
            12 + (key_root + 2) % 12,
            12 + (key_root + 4) % 12,
            (key_root + 5) % 12,
            (key_root + 7) % 12,
            12 + (key_root + 9) % 12,
        }
    # Natural/Harmonic minor: i, III, iv, v/V, VI, VII
    return {
        12 + (key_root % 12),
        (key_root + 3) % 12,
        12 + (key_root + 5) % 12,
        12 + (key_root + 7) % 12,
        (key_root + 7) % 12,
        (key_root + 8) % 12,
        (key_root + 10) % 12,
    }


def _detect_key(global_chroma: np.ndarray) -> tuple[str, int, str]:
    best_corr = -1e9
    best_root = 0
    best_mode = "Major"
    c = global_chroma - global_chroma.mean()
    c_norm = np.linalg.norm(c) or 1.0

    for root in range(12):
        for prof, mode in ((KS_MAJOR, "Major"), (KS_MINOR, "Minor")):
            shifted = np.roll(prof, root)
            p = shifted - shifted.mean()
            corr = float(np.dot(c, p) / (c_norm * (np.linalg.norm(p) or 1.0)))
            if corr > best_corr:
                best_corr = corr
                best_root = root
                best_mode = mode
    return f"{NOTE_NAMES[best_root]} {best_mode}", best_root, best_mode


def _load_mix(paths: list[Path], sr: int = 22050) -> np.ndarray | None:
    mix: np.ndarray | None = None
    count = 0
    for p in paths:
        if not p.exists():
            continue
        try:
            y, _ = librosa.load(str(p), sr=sr, mono=True)
            if y.size == 0:
                continue
            if mix is None:
                mix = y.astype(np.float32)
            else:
                n = max(mix.size, y.size)
                if mix.size < n:
                    mix = np.pad(mix, (0, n - mix.size))
                if y.size < n:
                    y = np.pad(y, (0, n - y.size))
                mix = mix + y.astype(np.float32)
            count += 1
        except Exception:
            continue
    if mix is None or count == 0:
        return None
    return mix / float(count)


def analyze_job_harmony_sync(job_dir: Path, stems_dir: Path, duration: float) -> dict[str, Any]:
    """
    Analyze isolated harmonic + bass + drum stems of a job using librosa CQT +
    tuning correction + beat-synchronous Viterbi HMM decoding.
    """
    sr = 22050
    hop_length = 512

    harmonic_candidates = [
        stems_dir / "piano.wav",
        stems_dir / "guitar.wav",
        stems_dir / "other.wav",
        stems_dir / "wind_brass.wav",
    ]
    bass_path = stems_dir / "bass.wav"
    drum_candidates = [stems_dir / "kick.wav", stems_dir / "snare.wav", stems_dir / "drums.wav"]

    y_harm = _load_mix([p for p in harmonic_candidates if p.exists()] or [bass_path], sr=sr)
    y_bass = _load_mix([bass_path], sr=sr) if bass_path.exists() else None
    y_drums = _load_mix([p for p in drum_candidates if p.exists()], sr=sr)

    if y_harm is None:
        return {
            "mode": "fallback",
            "key": "C Major",
            "keyRoot": 0,
            "keyMode": "Major",
            "bpm": 120,
            "tuningCents": 0,
            "duration": float(duration or 0),
            "segments": [],
        }

    real_dur = float(duration or (len(y_harm) / sr))

    # 1. Estimate concert tuning offset (crucial for live worship / acoustic recordings!)
    try:
        tuning = float(librosa.estimate_tuning(y=y_harm, sr=sr))
    except Exception:
        tuning = 0.0

    # 2. Extract clean harmonic-only CQT chromagram (36 bins/octave -> 12 pitch classes)
    y_h_only = librosa.effects.harmonic(y_harm, margin=2.0)
    chroma_h = librosa.feature.chroma_cqt(
        y=y_h_only,
        sr=sr,
        hop_length=hop_length,
        tuning=tuning,
        bins_per_octave=36,
        n_octaves=5,
        fmin=librosa.note_to_hz("C2"),
    )

    # 3. Extract dedicated low-end Bass CQT chromagram for rock-solid root note locking!
    if y_bass is not None:
        chroma_b = librosa.feature.chroma_cqt(
            y=y_bass,
            sr=sr,
            hop_length=hop_length,
            tuning=tuning,
            bins_per_octave=36,
            n_octaves=3,
            fmin=librosa.note_to_hz("E1"),
        )
        min_t = min(chroma_h.shape[1], chroma_b.shape[1])
        chroma_h = chroma_h[:, :min_t]
        chroma_b = chroma_b[:, :min_t]
    else:
        chroma_b = np.zeros_like(chroma_h)

    # Combined weighted chroma for key & chord scoring
    chroma_combined = chroma_h + 0.65 * chroma_b

    # 4. Global Key Detection (Krumhansl-Schmuckler)
    global_chroma = chroma_combined.sum(axis=1)
    key_name, key_root, key_mode = _detect_key(global_chroma)
    diatonic_set = _diatonic_chord_indices(key_root, key_mode)

    # 5. Beat Tracking on drums (or harmonic onset if no drums)
    y_beat_src = y_drums if y_drums is not None else y_harm
    try:
        tempo_arr, beat_frames = librosa.beat.beat_track(y=y_beat_src, sr=sr, hop_length=hop_length)
        bpm = int(round(float(np.atleast_1d(tempo_arr)[0])))
        if bpm < 55:
            bpm *= 2
        elif bpm > 185:
            bpm = int(round(bpm / 2))
    except Exception:
        bpm = 100
        beat_frames = np.arange(0, chroma_combined.shape[1], int(round(0.6 * sr / hop_length)))

    # Ensure clean beat boundaries spanning 0..end
    n_frames = chroma_combined.shape[1]
    beats = np.unique(np.concatenate(([0], beat_frames[beat_frames < n_frames], [n_frames - 1])))
    if len(beats) < 4:
        step_f = max(8, int(round(0.5 * sr / hop_length)))
        beats = np.arange(0, n_frames, step_f)
        if beats[-1] != n_frames - 1:
            beats = np.append(beats, n_frames - 1)

    # 6. Beat-Synchronous Chroma + Bass Root Aggregation
    n_beats = len(beats) - 1
    beat_scores = np.zeros((24, n_beats), dtype=np.float64)

    for b_idx in range(n_beats):
        f0, f1 = int(beats[b_idx]), max(int(beats[b_idx]) + 1, int(beats[b_idx + 1]))
        ch_vec = np.median(chroma_combined[:, f0:f1], axis=1)
        ch_norm = np.linalg.norm(ch_vec)
        if ch_norm > 1e-6:
            ch_vec = ch_vec / ch_norm

        bass_vec = np.median(chroma_b[:, f0:f1], axis=1)
        b_norm = np.linalg.norm(bass_vec)
        if b_norm > 1e-6:
            bass_vec = bass_vec / b_norm

        # Cosine similarity against 24 Major/Minor templates
        sim = CHORD_TEMPLATES @ ch_vec  # (24,)

        # Add strong Bass-root bonus (locks root accurately: e.g. G vs Em vs C!)
        for c_idx in range(24):
            root_pc = CHORD_META[c_idx][0]
            sim[c_idx] += 0.34 * bass_vec[root_pc]
            if c_idx in diatonic_set:
                sim[c_idx] += 0.14  # gentle diatonic prior for the detected key

        # Convert to pseudo-probabilities via temperature-scaled softmax
        logits = (sim - sim.max()) * 7.5
        probs = np.exp(logits)
        probs /= probs.sum() + 1e-12
        beat_scores[:, b_idx] = probs

    # 7. Viterbi HMM Decoding (smooths chords cleanly onto musical beats/bars!)
    stay_prob = 0.78
    move_prob = (1.0 - stay_prob) / 23.0
    transition = np.full((24, 24), move_prob, dtype=np.float64)
    np.fill_diagonal(transition, stay_prob)
    # Slightly favor transitions into diatonic chords
    for d in diatonic_set:
        transition[:, d] *= 1.35
    transition /= transition.sum(axis=1, keepdims=True)

    path = librosa.sequence.viterbi(beat_scores, transition)

    # 8. Merge consecutive identical chords into clean ChordSegment[]
    beat_times = librosa.frames_to_time(beats, sr=sr, hop_length=hop_length)
    segments: list[dict[str, Any]] = []
    for b_idx, chord_idx in enumerate(path):
        root, qual, pcs = CHORD_META[int(chord_idx)]
        chord_label = _format_chord(root, qual)
        t_start = round(float(beat_times[b_idx]), 3)
        t_end = round(float(min(real_dur, beat_times[b_idx + 1])), 3)
        if segments and segments[-1]["chord"] == chord_label:
            segments[-1]["end"] = t_end
        else:
            segments.append({
                "chord": chord_label,
                "root": root,
                "quality": qual,
                "pitchClasses": pcs,
                "start": t_start,
                "end": t_end,
            })

    result = {
        "mode": "cqt_viterbi",
        "key": key_name,
        "keyRoot": key_root,
        "keyMode": key_mode,
        "bpm": bpm,
        "tuningCents": int(round(tuning * 100)),
        "duration": round(real_dur, 3),
        "segments": segments,
    }
    if job_dir.exists():
        (job_dir / "analysis.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def load_cached_analysis(job_dir: Path) -> dict[str, Any] | None:
    p = job_dir / "analysis.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
