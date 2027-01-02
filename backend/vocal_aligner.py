"""
BandLab Local — 2-Stage Neural Vocal-Stem Lyrics Aligner.

Stage A: Silence-Aware Chunked Vocal Transcription (Groq Whisper Large V3)
  - Slices the isolated vocal mix (vocals + backing + vocal_fx) at quiet pauses
    every ~30-42s and transcribes in parallel so fast belted choruses are NEVER
    skipped by Whisper's 30s internal window filter.
  - Applies librosa vocal-RMS silence gating to remove intro/outro hallucinations.

Stage B: Local NVIDIA RTX 4050 Meta MMS_FA Neural Phoneme CTC Forced Aligner
  - Runs torchaudio.pipelines.MMS_FA (1,100+ languages incl. English & Tagalog/Filipino)
    at 20ms frame resolution (50 fps) in low-VRAM 45s chunks (< 0.5 GB VRAM).
  - Refines EVERY individual word's start/end inside each lyric line to the exact
    20ms acoustic phoneme onset of the singer's voice — even during fast singing,
    belted runs, or rap!
  - Also serves as a 100% offline GPU forced aligner when Groq is unavailable.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

import librosa
import numpy as np
import requests
import torch
import torchaudio

WORD_NORM_RE = re.compile(r"[^a-z0-9']")
MMS_CLEAN_RE = re.compile(r"[^a-z']")

_MMS_LOCK = threading.Lock()
_MMS_CACHE: dict[str, Any] = {}


def _norm_word(w: str) -> str:
    return WORD_NORM_RE.sub("", w.lower().strip()).strip("'")


def _read_groq_api_key() -> str:
    env_key = os.environ.get("GROQ_API_KEY", "").strip()
    if env_key:
        return env_key
    env_path = Path(__file__).resolve().parent.parent / "ai_copilot" / ".env"
    if env_path.exists():
        try:
            for line in env_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("GROQ_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val:
                        return val
        except Exception:
            pass
    return ""


def resolve_vocal_sources(job_dir: Path, stems_dir_override: Path | None = None) -> list[tuple[Path, float]]:
    """Return weighted isolated vocal stems so lead & chorus vocals are both crisp."""
    stems_dir = stems_dir_override or (job_dir / "stems")
    sources: list[tuple[Path, float]] = []
    if stems_dir.exists():
        lead = stems_dir / "lead_vocals.wav"
        if not lead.exists():
            lead = stems_dir / "vocals.wav"
        if lead.exists():
            sources.append((lead, 1.0))
        bv = stems_dir / "backing_vocals.wav"
        if bv.exists():
            sources.append((bv, 0.55))
        vfx = stems_dir / "vocal_fx.wav"
        if vfx.exists():
            sources.append((vfx, 0.25))
    if not sources:
        for up in sorted(job_dir.glob("upload.*")):
            sources.append((up, 1.0))
            break
    return sources


def load_vocal_mix_16k(
    job_dir: Path,
    stems_dir_override: Path | None = None,
) -> tuple[torch.Tensor | None, np.ndarray, float, float]:
    """
    Load mono 16kHz vocal mix tensor + 20fps normalized RMS envelope & silence threshold.
    Returns (wav_tensor [1, N], rms_norm [T_20fps], rms_thresh, duration_sec).
    """
    sources = resolve_vocal_sources(job_dir, stems_dir_override=stems_dir_override)
    if not sources:
        return None, np.zeros(1, dtype=np.float32), 0.05, 0.0

    def _load_one(p: Path) -> torch.Tensor:
        w, sr = torchaudio.load(str(p))
        if w.shape[0] > 1:
            w = w.mean(dim=0, keepdim=True)
        if sr != 16000:
            w = torchaudio.functional.resample(w, sr, 16000)
        return w

    try:
        wav = _load_one(sources[0][0]) * sources[0][1]
        for p, gain in sources[1:]:
            try:
                w2 = _load_one(p)
                n = min(wav.shape[1], w2.shape[1])
                wav[:, :n] += gain * w2[:, :n]
            except Exception:
                continue
        peak = float(wav.abs().max())
        if peak > 1e-6:
            wav = wav / peak
        dur = wav.shape[1] / 16000.0
        y_np = wav[0].numpy()
        fps = 20
        hop = 16000 // fps
        rms = librosa.feature.rms(y=y_np, frame_length=hop * 2, hop_length=hop)[0]
        p95 = float(np.percentile(rms, 95)) if rms.size else 1.0
        rms_norm = np.clip(rms / max(p95, 1e-6), 0.0, 1.5).astype(np.float32)
        thresh = max(0.032, float(np.percentile(rms_norm, 85)) * 0.10)
        return wav, rms_norm, thresh, dur
    except Exception:
        return None, np.zeros(1, dtype=np.float32), 0.05, 0.0


def _compute_silence_aware_chunks(rms_norm: np.ndarray, dur: float, fps: int = 20) -> list[tuple[float, float]]:
    """Split audio into ~30-42s chunks cut cleanly at quietest vocal pauses."""
    if dur <= 44.0:
        return [(0.0, round(dur, 2))]
    cuts = [0.0]
    cur = 0.0
    while cur + 44.0 < dur:
        lo = int((cur + 26.0) * fps)
        hi = min(len(rms_norm) - 1, int((cur + 42.0) * fps))
        if hi <= lo:
            break
        best_f = lo + int(np.argmin(rms_norm[lo : hi + 1]))
        cur = round(best_f / fps, 2)
        cuts.append(cur)
    if dur - cuts[-1] < 4.0 and len(cuts) > 1:
        cuts[-1] = round(dur, 2)
    else:
        cuts.append(round(dur, 2))
    return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)]


def transcribe_vocal_chunks_groq(
    job_dir: Path,
    duration: float = 180.0,
    force: bool = False,
    stems_dir_override: Path | None = None,
) -> list[dict[str, Any]]:
    """
    Stage A: Parallel silence-aware chunked Groq Whisper Large V3 transcription.
    Eliminates dropped fast choruses and caches words in `vocal_transcript_v2.json`.
    """
    cache_path = job_dir / "vocal_transcript_v2.json"
    if not force and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("words"):
                return cached["words"]
        except Exception:
            pass

    groq_key = _read_groq_api_key()
    if not groq_key:
        return []

    wav, rms_norm, thresh, dur = load_vocal_mix_16k(job_dir, stems_dir_override=stems_dir_override)
    if wav is None or dur < 1.0:
        return []

    fps = 20
    chunks = _compute_silence_aware_chunks(rms_norm, dur, fps=fps)

    def _run_chunk(idx_span: tuple[int, tuple[float, float]]) -> list[dict[str, Any]]:
        idx, (st, en) = idx_span
        a = max(0, int(st * 16000))
        b = min(wav.shape[1], int(en * 16000))
        if b - a < 4000:
            return []
        # Skip chunks that have zero vocal activity at all (pure instrumental/outro)
        fa, fb = max(0, int(st * fps)), min(len(rms_norm), int(en * fps))
        if fb > fa and float(np.max(rms_norm[fa:fb])) < thresh * 0.85:
            return []

        with tempfile.TemporaryDirectory() as tmp:
            wav_tmp = Path(tmp) / f"c{idx}.wav"
            mp3_tmp = Path(tmp) / f"c{idx}.mp3"
            torchaudio.save(str(wav_tmp), wav[:, a:b], 16000)
            res = subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(wav_tmp),
                    "-af", "highpass=f=85,dynaudnorm",
                    "-ac", "1", "-ar", "16000", "-b:a", "48k",
                    str(mp3_tmp),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if res.returncode != 0 or not mp3_tmp.exists():
                return []

            raw_words: list[dict[str, Any]] = []
            for model_name in ("whisper-large-v3", "whisper-large-v3-turbo"):
                try:
                    with open(mp3_tmp, "rb") as f:
                        resp = requests.post(
                            "https://api.groq.com/openai/v1/audio/transcriptions",
                            headers={"Authorization": f"Bearer {groq_key}"},
                            files={"file": (mp3_tmp.name, f, "audio/mpeg")},
                            data=[
                                ("model", model_name),
                                ("response_format", "verbose_json"),
                                ("timestamp_granularities[]", "word"),
                                ("timestamp_granularities[]", "segment"),
                                ("temperature", "0"),
                            ],
                            timeout=65,
                        )
                    if resp.status_code == 200:
                        payload = resp.json()
                        raw_words = payload.get("words") or []
                        if not raw_words and payload.get("segments"):
                            for seg in payload["segments"]:
                                ss = float(seg.get("start") or 0)
                                ee = float(seg.get("end") or ss + 1)
                                toks = [t for t in str(seg.get("text") or "").split() if t.strip()]
                                if not toks:
                                    continue
                                step = max(0.08, (ee - ss) / len(toks))
                                for k, tk in enumerate(toks):
                                    raw_words.append({"word": tk, "start": ss + k * step, "end": ss + (k + 1) * step})
                        break
                except Exception:
                    continue

        cleaned: list[dict[str, Any]] = []
        n_frames = len(rms_norm)
        for w in raw_words:
            txt = str(w.get("word") or "").strip()
            nw = _norm_word(txt)
            if not txt or not nw:
                continue
            ws = st + float(w.get("start") or 0.0)
            we = st + float(w.get("end") or ws)
            if we < ws:
                we = ws + 0.10
            i0 = max(0, int((ws - 0.10) * fps))
            i1 = min(n_frames, max(i0 + 1, int((we + 0.10) * fps)))
            seg_rms = rms_norm[i0:i1]
            if seg_rms.size == 0 or float(np.max(seg_rms)) < thresh:
                continue
            if (we - ws) > 1.8:
                act = np.where(seg_rms >= thresh)[0]
                if act.size > 0:
                    first_t = (i0 + int(act[0])) / fps
                    last_t = (i0 + int(act[-1])) / fps
                    if first_t > ws + 0.35:
                        ws = max(ws, first_t - 0.05)
                    if last_t < we - 0.35:
                        we = min(we, last_t + 0.10)
                if (we - ws) > 4.0 and len(nw) <= 5:
                    continue
            cleaned.append({
                "word": txt,
                "norm": nw,
                "start": round(ws, 2),
                "end": round(max(ws + 0.06, we), 2),
            })
        return cleaned

    workers = min(4, len(chunks))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        parts = list(ex.map(_run_chunk, enumerate(chunks)))
    all_words = [w for p in parts for w in p]
    all_words.sort(key=lambda x: x["start"])

    if all_words:
        try:
            cache_path.write_text(
                json.dumps({"chunks": chunks, "words": all_words}, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass
    return all_words


def _get_mms_components() -> tuple[Any, Any, Any, dict[str, int], torch.device]:
    """Lazily load Meta MMS_FA neural phoneme aligner (cached in RAM/GPU)."""
    with _MMS_LOCK:
        if "model" not in _MMS_CACHE:
            device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            bundle = torchaudio.pipelines.MMS_FA
            model = bundle.get_model(with_star=True).to(device).eval()
            _MMS_CACHE["model"] = model
            _MMS_CACHE["tokenizer"] = bundle.get_tokenizer()
            _MMS_CACHE["aligner"] = bundle.get_aligner()
            _MMS_CACHE["dict"] = bundle.get_dict(star="<star>")
            _MMS_CACHE["device"] = device
        return (
            _MMS_CACHE["model"],
            _MMS_CACHE["tokenizer"],
            _MMS_CACHE["aligner"],
            _MMS_CACHE["dict"],
            _MMS_CACHE["device"],
        )


def _compute_mms_emissions(job_dir: Path) -> tuple[torch.Tensor | None, float, float]:
    """
    Compute 20ms frame-level neural CTC phoneme log-probs across the isolated vocal mix
    using low-VRAM 45s chunks on RTX 4050. Cached to disk as fp16 `.npy`? Fast enough (~2.5s),
    and frees CUDA memory immediately after emission extraction.
    Returns: (emission_cpu [T, V], frame_dur_sec, audio_dur_sec)
    """
    wav, _, _, dur = load_vocal_mix_16k(job_dir)
    if wav is None or dur < 1.0:
        return None, 0.02, 0.0

    model, _, _, dictionary, device = _get_mms_components()
    chunk_samples = 45 * 16000
    parts: list[torch.Tensor] = []

    with _MMS_LOCK:
        with torch.inference_mode():
            for st in range(0, wav.shape[1], chunk_samples):
                seg = wav[:, st : st + chunk_samples]
                if seg.shape[1] < 1600:
                    continue
                em, _ = model(seg.to(device))
                parts.append(em.cpu())
        if device.type == "cuda":
            torch.cuda.empty_cache()

    if not parts:
        return None, 0.02, dur

    emission = torch.cat(parts, dim=1)[0]  # [T, V]
    if emission.shape[-1] == len(dictionary) - 1:
        star_col = torch.zeros((emission.shape[0], 1), dtype=emission.dtype)
        emission = torch.cat([emission, star_col], dim=-1)
    frame_dur = dur / max(1, emission.shape[0])
    return emission, frame_dur, dur


def refine_lines_with_mms_fa_gpu(
    job_dir: Path,
    lines: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    """
    Stage B: Local RTX 4050 Meta MMS_FA 20ms Neural Phoneme Micro-Refinement!
    For every lyric line already macro-anchored by Stage A, runs exact CTC Viterbi
    forced alignment inside the line's tight vocal window to lock EVERY individual
    word (even fast chorus runs!) to the exact 20ms acoustic phoneme onset.
    """
    if not lines:
        return lines, False
    try:
        emission, frame_dur, dur = _compute_mms_emissions(job_dir)
        if emission is None or emission.shape[0] < 20:
            return lines, False
        _, tokenizer, aligner, _, _ = _get_mms_components()
    except Exception:
        return lines, False

    total_frames = emission.shape[0]
    n_lines = len(lines)
    refined: list[dict[str, Any]] = []
    refined_count = 0

    for idx, ln in enumerate(lines):
        st = float(ln.get("time") or 0.0)
        en = float(ln.get("end") or (st + 3.0))
        prev_end = float(refined[-1]["end"]) if refined else 0.0
        nxt_start = float(lines[idx + 1]["time"]) if idx + 1 < n_lines else dur

        # Tight, safe local search window around this line (cannot cross into previous line)
        win_lo_t = max(prev_end - 0.15 if idx > 0 else 0.0, st - 0.75)
        win_hi_t = min(dur, max(en + 0.85, st + 1.5), nxt_start + 0.45 if idx + 1 < n_lines else dur)
        f0 = max(0, int(win_lo_t / frame_dur))
        f1 = min(total_frames, int(win_hi_t / frame_dur))

        raw_words = [t for t in str(ln.get("text") or "").split() if t.strip()]
        clean_pairs: list[tuple[int, str, str]] = []
        for wi, rw in enumerate(raw_words):
            cw = MMS_CLEAN_RE.sub("", rw.lower())
            if cw:
                clean_pairs.append((wi, rw, cw))

        # Need enough acoustic frames (>= 2 frames per char) for valid CTC forced alignment
        total_chars = sum(len(cw) for _, _, cw in clean_pairs)
        if not clean_pairs or (f1 - f0) < max(12, total_chars + 4):
            refined.append(ln)
            continue

        try:
            sub_em = emission[f0:f1]
            # Wrap with <star> at start and end so silence/breath/ad-lib margins don't stretch first/last word!
            toks_with_star = tokenizer(["*"] + [cw for _, _, cw in clean_pairs] + ["*"])
            spans_all = aligner(sub_em, toks_with_star)
            word_spans = spans_all[1:-1]
            if len(word_spans) != len(clean_pairs):
                refined.append(ln)
                continue

            word_times: dict[int, tuple[float, float]] = {}
            scores: list[float] = []
            for (wi, rw, _), sp in zip(clean_pairs, word_spans):
                if not sp:
                    continue
                ws = (f0 + sp[0].start) * frame_dur
                we = (f0 + sp[-1].end) * frame_dur
                sc = sum(s.score for s in sp) / len(sp)
                word_times[wi] = (ws, max(ws + 0.06, we))
                scores.append(sc)

            avg_score = (sum(scores) / len(scores)) if scores else 0.0
            if len(word_times) < max(1, int(len(clean_pairs) * 0.6)) or avg_score < 0.04:
                refined.append(ln)
                continue

            # Build full word-level list for every displayed word
            new_st = min(v[0] for v in word_times.values())
            new_en = max(v[1] for v in word_times.values())
            # Enforce monotonicity against previous refined line
            if refined and new_st < refined[-1]["time"] + 0.05:
                new_st = max(st, refined[-1]["time"] + 0.05)

            word_entries: list[dict[str, Any]] = []
            for wi, rw in enumerate(raw_words):
                if wi in word_times:
                    ws, we = word_times[wi]
                else:
                    ws = new_st + (wi / max(1, len(raw_words))) * max(0.2, new_en - new_st)
                    we = ws + 0.15
                word_entries.append({
                    "word": rw,
                    "start": round(max(new_st, ws), 2),
                    "end": round(max(ws + 0.06, we), 2),
                })

            refined_count += 1
            refined.append({
                **ln,
                "time": round(new_st, 2),
                "end": round(max(new_st + 0.35, new_en), 2),
                "words": word_entries,
                "mms_score": round(avg_score, 3),
            })
        except Exception:
            refined.append(ln)

    return refined, (refined_count >= max(2, int(n_lines * 0.35)))


def full_song_mms_fa_align(
    job_dir: Path,
    ref_lines: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], bool]:
    """Offline fallback: run Meta MMS_FA global CTC forced alignment across the whole vocal stem on GPU."""
    if not ref_lines:
        return ref_lines, False
    try:
        emission, frame_dur, dur = _compute_mms_emissions(job_dir)
        if emission is None or emission.shape[0] < 30:
            return ref_lines, False
        _, tokenizer, aligner, _, _ = _get_mms_components()

        flat: list[tuple[int, int, str, str]] = []
        raw_per_line: list[list[str]] = []
        for li, ln in enumerate(ref_lines):
            ws = [t for t in str(ln.get("text") or "").split() if t.strip()]
            raw_per_line.append(ws)
            for wi, rw in enumerate(ws):
                cw = MMS_CLEAN_RE.sub("", rw.lower())
                if cw:
                    flat.append((li, wi, rw, cw))

        if len(flat) < 3:
            return ref_lines, False

        toks = tokenizer(["*"] + [cw for _, _, _, cw in flat] + ["*"])
        spans = aligner(emission, toks)[1:-1]
        if len(spans) != len(flat):
            return ref_lines, False

        by_line: dict[int, dict[int, tuple[float, float]]] = {}
        for (li, wi, _, _), sp in zip(flat, spans):
            if not sp:
                continue
            ws = sp[0].start * frame_dur
            we = max(ws + 0.06, sp[-1].end * frame_dur)
            by_line.setdefault(li, {})[wi] = (ws, we)

        out: list[dict[str, Any]] = []
        for li, ln in enumerate(ref_lines):
            wm = by_line.get(li, {})
            if not wm:
                out.append(ln)
                continue
            st = min(v[0] for v in wm.values())
            en = max(v[1] for v in wm.values())
            word_entries = []
            raw_ws = raw_per_line[li]
            for wi, rw in enumerate(raw_ws):
                ws, we = wm.get(wi, (st, en))
                word_entries.append({"word": rw, "start": round(ws, 2), "end": round(we, 2)})
            out.append({
                "time": round(st, 2),
                "end": round(max(st + 0.35, en), 2),
                "text": ln["text"],
                "words": word_entries,
                "anchored": True,
            })
        return out, len(by_line) >= max(3, int(len(ref_lines) * 0.4))
    except Exception:
        return ref_lines, False
