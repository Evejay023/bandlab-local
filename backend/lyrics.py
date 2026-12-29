"""
BandLab Local — Studio-Grade Vocal-Synced Lyrics Engine.

Pipeline:
1. Fetch clean reference lyrics (Tier 1: LRCLIB, Tier 2: YouTube Captions, Tier 3: Cloud AI)
2. Extract word-level timestamps directly from the isolated vocal stems
   (vocals.wav + subtle backing_vocals.wav + vocal_fx.wav) via Groq Whisper Large V3
   with librosa vocal-RMS silence gating to remove intro/outro hallucinations.
   Cached in `vocal_transcript.json` for instant re-alignment.
3. Run Monotonic Word-Level Dynamic Programming Forced Alignment to lock clean
   official lyrics (and individual karaoke words!) onto the exact singing voice
   of THIS specific recording (handles live concerts, music video intros, tempo
   drift, covers, and ad-libs).
4. If reference lyrics don't cover the recording (e.g. live multi-song medleys
   or rare OPM worship recordings), emit clean phrase-grouped Whisper vocal lines
   directly with word-level karaoke timings.
5. Offline fallback (no Groq key): Vocal-Activity RMS Cross-Correlation Offset
   Alignment locks LRCLIB timestamps onto the real vocal stem onset.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np
import requests

from vocal_aligner import (
    full_song_mms_fa_align,
    refine_lines_with_mms_fa_gpu,
    transcribe_vocal_chunks_groq,
)

LRC_LINE_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)")
VTT_TIME_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
WORD_NORM_RE = re.compile(r"[^a-z0-9']")

# v3: Silence-aware chunked Whisper Large V3 + Live-Skip Pruning + RTX 4050 MMS_FA 20ms Phoneme Alignment
LYRICS_SCHEMA_VERSION = 3


def clean_track_query(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"[\[\(].*?[\]\)]", " ", name)
    name = re.sub(
        r"\b(official|lyric|lyrics|video|audio|hd|4k|live|cover|mv|remastered|performance|full\s+song|album\s+launching\s+concert)\b",
        " ",
        name,
        flags=re.IGNORECASE,
    )
    name = re.sub(r"[|_]+", " ", name)
    name = re.sub(r"\s+", " ", name).strip(" -")
    return name or Path(filename).stem


def _build_query_variants(raw_query: str) -> list[str]:
    base = clean_track_query(raw_query)
    variants: list[str] = [base]
    parts = [p.strip() for p in re.split(r"\s*[-|+]\s*", base) if p.strip()]
    if len(parts) >= 2:
        variants.append(f"{parts[0]} {parts[1]}")
        variants.append(parts[0])
    no_w = re.sub(r"\bworship\b", "", base, flags=re.IGNORECASE).strip()
    if no_w and no_w not in variants:
        variants.append(no_w)
    seen: set[str] = set()
    out: list[str] = []
    for v in variants:
        k = v.lower().strip()
        if len(k) >= 3 and k not in seen:
            seen.add(k)
            out.append(v.strip())
    return out[:4]


def _norm_word(w: str) -> str:
    s = WORD_NORM_RE.sub("", w.lower().strip())
    return s.strip("'")


def _word_sim(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) >= 3 and len(b) >= 3 and (a.startswith(b) or b.startswith(a)):
        return 0.85
    r = SequenceMatcher(None, a, b).ratio()
    return r if r >= 0.72 else 0.0


def parse_lrc(lrc_text: str, duration: float = 180.0) -> tuple[list[dict[str, Any]], bool]:
    """Parse LRC timestamped lyrics, or auto-distribute plain lines across duration."""
    lines: list[dict[str, Any]] = []
    for raw in lrc_text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        matches = list(LRC_LINE_RE.finditer(raw))
        if matches:
            text = re.sub(r"\[\d{1,2}:\d{2}(?:\.\d{1,3})?\]", "", raw).strip()
            if not text:
                continue
            for m in matches:
                mm = int(m.group(1))
                ss = int(m.group(2))
                frac = m.group(3) or "0"
                ms = int(frac.ljust(3, "0")[:3]) / 1000.0
                lines.append({"time": round(mm * 60 + ss + ms, 2), "text": text})
    if lines:
        lines.sort(key=lambda x: x["time"])
        for i, ln in enumerate(lines):
            nxt = lines[i + 1]["time"] if i + 1 < len(lines) else min(duration or (ln["time"] + 5.0), ln["time"] + 6.0)
            ln["end"] = round(max(ln["time"] + 0.5, min(nxt, ln["time"] + 8.0)), 2)
        return lines, True

    plain = [ln.strip() for ln in lrc_text.splitlines() if ln.strip() and not ln.strip().startswith("[")]
    if not plain:
        return [], False
    usable = max(20.0, (duration or 180.0) * 0.86)
    start_offset = (duration or 180.0) * 0.07
    step = usable / max(1, len(plain))
    distributed = [
        {
            "time": round(start_offset + i * step, 2),
            "end": round(start_offset + (i + 1) * step, 2),
            "text": txt,
        }
        for i, txt in enumerate(plain)
    ]
    return distributed, False


def _query_lrclib_once(q: str, duration: float) -> dict[str, Any] | None:
    url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q})
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "BandLabLocal/1.0 (https://github.com/Evejay023/bandlab-local)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=7) as resp:
            items = json.loads(resp.read().decode("utf-8"))
        if not isinstance(items, list) or not items:
            return None

        def score_item(it: dict[str, Any]) -> tuple[int, float]:
            has_sync = 1 if it.get("syncedLyrics") else 0
            dur = float(it.get("duration") or 0)
            dur_diff = abs(dur - duration) if (dur > 0 and duration > 0) else 999.0
            return (has_sync, -dur_diff)

        best = max(items[:10], key=score_item)
        raw_lrc = best.get("syncedLyrics") or best.get("plainLyrics") or ""
        lines, is_synced = parse_lrc(raw_lrc, duration)
        if not lines:
            return None
        return {
            "query": q,
            "source": "lrclib",
            "track_name": best.get("trackName") or "",
            "artist_name": best.get("artistName") or "",
            "synced": is_synced,
            "lines": lines,
            "raw": raw_lrc,
        }
    except Exception:
        return None


def _parse_vtt(vtt_text: str) -> list[dict[str, Any]]:
    lines: list[dict[str, Any]] = []
    blocks = re.split(r"\r?\n\r?\n", vtt_text)
    last_txt = ""
    for blk in blocks:
        m = VTT_TIME_RE.search(blk)
        if not m:
            continue
        hh = int(m.group(1) or 0)
        mm = int(m.group(2))
        ss = int(m.group(3))
        ms = int(m.group(4))
        ts = round(hh * 3600 + mm * 60 + ss + ms / 1000.0, 2)
        eh = int(m.group(5) or 0)
        em = int(m.group(6))
        es = int(m.group(7))
        ems = int(m.group(8))
        te = round(eh * 3600 + em * 60 + es + ems / 1000.0, 2)
        body_lines = []
        for ln in blk.splitlines():
            if VTT_TIME_RE.search(ln) or ln.strip().upper().startswith(("WEBVTT", "KIND:", "LANGUAGE:", "NOTE")):
                continue
            clean = re.sub(r"<[^>]+>", "", ln).strip()
            clean = re.sub(r"\[(?:Music|Applause|Cheering)\]", "", clean, flags=re.IGNORECASE).strip()
            if clean:
                body_lines.append(clean)
        txt = " ".join(body_lines).strip()
        if not txt or txt.lower() == last_txt.lower():
            continue
        last_txt = txt
        lines.append({"time": ts, "end": max(ts + 0.5, te), "text": txt})
    return lines


def _fetch_yt_captions_sync(query: str) -> dict[str, Any] | None:
    """Tier 2: Grab real timed YouTube captions."""
    with tempfile.TemporaryDirectory() as tmp:
        out_tpl = str(Path(tmp) / "sub")
        cmd = [
            sys.executable, "-m", "yt_dlp",
            "--skip-download",
            "--write-subs", "--write-auto-subs",
            "--sub-langs", "en,tl,fil,en-orig",
            "--sub-format", "vtt",
            "--no-playlist",
            "--js-runtimes", "node",
            "--force-ipv4",
            "-o", out_tpl,
            f"ytsearch1:{query} lyric video",
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=16)
            vtt_files = list(Path(tmp).glob("*.vtt"))
            if not vtt_files:
                return None
            vtt_text = vtt_files[0].read_text(encoding="utf-8", errors="ignore")
            lines = _parse_vtt(vtt_text)
            if len(lines) < 3:
                return None
            raw = "\n".join(f"[{int(l['time']//60):02d}:{l['time']%60:05.2f}] {l['text']}" for l in lines)
            return {
                "query": query,
                "source": "youtube_captions",
                "track_name": query,
                "artist_name": "YouTube Timed Captions",
                "synced": True,
                "lines": lines,
                "raw": raw,
            }
        except Exception:
            return None


def _fetch_ai_lyrics_sync(query: str, duration: float) -> dict[str, Any] | None:
    """Tier 3: Use configured Neon Bot Free Cloud AI if LRCLIB & YT captions miss."""
    ai_dir = Path(__file__).resolve().parent.parent / "ai_copilot"
    if not (ai_dir / "providers.py").exists():
        return None
    try:
        if str(ai_dir) not in sys.path:
            sys.path.insert(0, str(ai_dir))
        import providers as ai_providers  # type: ignore

        if ai_providers.get_provider_status()["ready_count"] == 0:
            return None
        txt, prov = ai_providers.chat_with_free_providers(
            "You are a lyrics lookup assistant. Return ONLY the clean song lyrics (one line per sung phrase, no commentary, no chords, no intro text). If you truly do not know the song, reply with ONLY: UNKNOWN",
            [{"role": "user", "content": f"Provide the lyrics for: {query}"}],
            max_tokens=550,
            temperature=0.2,
        )
        if not txt or "UNKNOWN" in txt.upper() or len(txt.splitlines()) < 4:
            return None
        lines, is_synced = parse_lrc(txt, duration)
        if not lines:
            return None
        return {
            "query": query,
            "source": f"ai_lyrics ({prov})",
            "track_name": query,
            "artist_name": prov,
            "synced": is_synced,
            "lines": lines,
            "raw": txt,
        }
    except Exception:
        return None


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


def _resolve_vocal_sources(job_dir: Path) -> list[tuple[Path, float]]:
    """Return weighted isolated vocal stems (lead + subtle backing + subtle fx) so choruses never drop out."""
    stems_dir = job_dir / "stems"
    sources: list[tuple[Path, float]] = []
    if stems_dir.exists():
        lead = stems_dir / "lead_vocals.wav"
        if not lead.exists():
            lead = stems_dir / "vocals.wav"
        if lead.exists():
            sources.append((lead, 1.0))
        bv = stems_dir / "backing_vocals.wav"
        if bv.exists():
            sources.append((bv, 0.45))
        vfx = stems_dir / "vocal_fx.wav"
        if vfx.exists():
            sources.append((vfx, 0.30))
    if not sources:
        for up in sorted(job_dir.glob("upload.*")):
            sources.append((up, 1.0))
            break
    return sources


def _compute_vocal_rms_envelope(vocal_path: Path, fps: int = 20) -> tuple[np.ndarray, float]:
    """Compute normalized vocal RMS energy at `fps` frames/sec to gate out silence hallucinations."""
    import librosa

    sr = 8000
    hop = max(1, sr // fps)
    y, _ = librosa.load(str(vocal_path), sr=sr, mono=True)
    if y.size == 0:
        return np.zeros(1, dtype=np.float32), 0.05
    rms = librosa.feature.rms(y=y, frame_length=hop * 2, hop_length=hop)[0]
    p95 = float(np.percentile(rms, 95)) if rms.size else 1.0
    if p95 > 1e-6:
        rms = np.clip(rms / p95, 0.0, 1.5)
    thresh = max(0.035, float(np.percentile(rms, 85)) * 0.11)
    return rms.astype(np.float32), thresh


def _encode_vocal_mix_mp3(sources: list[tuple[Path, float]], out_mp3: Path, duration: float) -> bool:
    if not sources:
        return False
    bitrate = "32k" if duration > 420 else "48k"
    if len(sources) == 1:
        cmd = [
            "ffmpeg", "-y", "-i", str(sources[0][0]),
            "-af", "highpass=f=85,dynaudnorm",
            "-ac", "1", "-ar", "16000", "-b:a", bitrate,
            str(out_mp3),
        ]
    else:
        inputs: list[str] = []
        fparts: list[str] = []
        labels: list[str] = []
        for idx, (p, vol) in enumerate(sources):
            inputs.extend(["-i", str(p)])
            fparts.append(f"[{idx}:a]volume={vol:.2f}[a{idx}]")
            labels.append(f"[a{idx}]")
        fc = ";".join(fparts) + f";{''.join(labels)}amix=inputs={len(sources)}:duration=longest:normalize=0,highpass=f=85,dynaudnorm[out]"
        cmd = [
            "ffmpeg", "-y", *inputs,
            "-filter_complex", fc,
            "-map", "[out]",
            "-ac", "1", "-ar", "16000", "-b:a", bitrate,
            str(out_mp3),
        ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return res.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 1024


def _filter_whisper_words_with_rms(
    raw_words: list[dict[str, Any]],
    rms: np.ndarray,
    thresh: float,
    fps: int = 20,
) -> list[dict[str, Any]]:
    """Remove Whisper hallucinations occurring during silent intros/breaks & tighten stretched word starts."""
    cleaned: list[dict[str, Any]] = []
    n_frames = len(rms)
    for w in raw_words:
        txt = str(w.get("word") or "").strip()
        if not txt or not _norm_word(txt):
            continue
        st = float(w.get("start") or 0.0)
        en = float(w.get("end") or st)
        if en < st:
            en = st + 0.12

        # Check vocal energy across [st - 0.10, en + 0.10]
        i0 = max(0, int((st - 0.10) * fps))
        i1 = min(n_frames, max(i0 + 1, int((en + 0.10) * fps)))
        seg_rms = rms[i0:i1]
        if seg_rms.size == 0:
            continue
        peak = float(np.max(seg_rms))
        if peak < thresh:
            continue

        # If Whisper stretched a single word over a long silence gap (e.g. 1.38 -> 7.28), tighten start to real onset
        if (en - st) > 1.8:
            active_idxs = np.where(seg_rms >= thresh)[0]
            if active_idxs.size > 0:
                first_active_t = (i0 + int(active_idxs[0])) / fps
                last_active_t = (i0 + int(active_idxs[-1])) / fps
                if first_active_t > st + 0.35:
                    st = max(st, first_active_t - 0.05)
                if last_active_t < en - 0.35:
                    en = min(en, last_active_t + 0.10)
            # Still absurdly long for a normal short word -> likely intro hallucination
            if (en - st) > 4.2 and len(_norm_word(txt)) <= 5:
                continue

        cleaned.append({
            "word": txt,
            "norm": _norm_word(txt),
            "start": round(st, 2),
            "end": round(max(st + 0.06, en), 2),
        })
    return cleaned


def transcribe_vocal_stems_sync(job_dir: Path, duration: float = 180.0, force: bool = False) -> list[dict[str, Any]]:
    """Transcribe isolated vocal stem via Groq Whisper Large V3 for exact word-level timestamps (cached)."""
    cache_path = job_dir / "vocal_transcript.json"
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

    sources = _resolve_vocal_sources(job_dir)
    if not sources:
        return []

    try:
        rms, thresh = _compute_vocal_rms_envelope(sources[0][0], fps=20)
    except Exception:
        rms, thresh = np.ones(10, dtype=np.float32), 0.0

    with tempfile.TemporaryDirectory() as tmp:
        mp3_path = Path(tmp) / "vocal_mix.mp3"
        if not _encode_vocal_mix_mp3(sources, mp3_path, duration):
            return []

        raw_words: list[dict[str, Any]] = []
        used_model = ""
        for model_name in ("whisper-large-v3", "whisper-large-v3-turbo"):
            try:
                with open(mp3_path, "rb") as f:
                    resp = requests.post(
                        "https://api.groq.com/openai/v1/audio/transcriptions",
                        headers={"Authorization": f"Bearer {groq_key}"},
                        files={"file": ("vocal_mix.mp3", f, "audio/mpeg")},
                        data=[
                            ("model", model_name),
                            ("response_format", "verbose_json"),
                            ("timestamp_granularities[]", "word"),
                            ("timestamp_granularities[]", "segment"),
                            ("temperature", "0"),
                        ],
                        timeout=95,
                    )
                if resp.status_code == 200:
                    payload = resp.json()
                    raw_words = payload.get("words") or []
                    if not raw_words and payload.get("segments"):
                        # Distribute segment words if model returned segments only
                        for seg in payload["segments"]:
                            st_s = float(seg.get("start") or 0)
                            en_s = float(seg.get("end") or st_s + 1)
                            toks = [t for t in str(seg.get("text") or "").split() if t.strip()]
                            if not toks:
                                continue
                            step = max(0.08, (en_s - st_s) / len(toks))
                            for k, tk in enumerate(toks):
                                raw_words.append({
                                    "word": tk,
                                    "start": st_s + k * step,
                                    "end": st_s + (k + 1) * step,
                                })
                    used_model = model_name
                    break
            except Exception:
                continue

    if not raw_words:
        return []

    words = _filter_whisper_words_with_rms(raw_words, rms, thresh, fps=20)
    try:
        cache_path.write_text(
            json.dumps({"model": used_model, "words": words}, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass
    return words


def _build_lines_from_whisper_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group word-level Whisper vocal timestamps into clean, singable karaoke lines."""
    if not words:
        return []
    lines: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []

    def flush() -> None:
        if not cur:
            return
        text = " ".join(w["word"] for w in cur).strip()
        if not text:
            cur.clear()
            return
        lines.append({
            "time": round(cur[0]["start"], 2),
            "end": round(max(cur[0]["start"] + 0.4, cur[-1]["end"]), 2),
            "text": text,
            "words": [{"word": w["word"], "start": w["start"], "end": w["end"]} for w in cur],
        })
        cur.clear()

    for w in words:
        if cur:
            gap = w["start"] - cur[-1]["end"]
            prev_txt = cur[-1]["word"]
            ends_sentence = prev_txt.endswith((".", "?", "!"))
            line_dur = w["start"] - cur[0]["start"]
            if gap >= 0.72 or (ends_sentence and len(cur) >= 3) or len(cur) >= 10 or line_dur >= 6.5:
                flush()
        cur.append(w)
    flush()
    return lines


def align_lines_to_whisper_words(
    ref_lines: list[dict[str, Any]],
    whisper_words: list[dict[str, Any]],
    orig_synced: bool,
    duration: float = 180.0,
) -> tuple[list[dict[str, Any]], float, float]:
    """
    Monotonic Word-Level Dynamic Programming Forced Aligner.
    Locks clean reference lyric lines (and individual words) onto exact Whisper vocal-stem timestamps.
    Returns: (aligned_lines, anchored_line_ratio, vocal_span_coverage)
    """
    if not ref_lines or not whisper_words:
        return ref_lines, 0.0, 0.0

    # Flatten reference words
    ref_tokens: list[tuple[int, int, str, str]] = []  # (line_idx, word_idx_in_line, raw, norm)
    line_raw_words: list[list[str]] = []
    for li, ln in enumerate(ref_lines):
        raw_ws = [t for t in str(ln.get("text") or "").split() if t.strip()]
        line_raw_words.append(raw_ws)
        for wi, rw in enumerate(raw_ws):
            nw = _norm_word(rw)
            if nw:
                ref_tokens.append((li, wi, rw, nw))

    n = len(ref_tokens)
    m = len(whisper_words)
    if n < 3 or m < 3:
        return ref_lines, 0.0, 0.0

    # Fast banded/full DP Needleman-Wunsch monotonic alignment
    # Scores tuned so real word matches strongly dominate skips, while skipped choruses stay cleanly unanchored
    skip_ref = -0.30
    skip_w = -0.18
    dp = np.full((n + 1, m + 1), -1e9, dtype=np.float32)
    bt = np.zeros((n + 1, m + 1), dtype=np.uint8)  # 1=diag, 2=up(skip_ref), 3=left(skip_w)

    dp[0, 0] = 0.0
    for i in range(1, n + 1):
        dp[i, 0] = i * skip_ref
        bt[i, 0] = 2
    for j in range(1, m + 1):
        dp[0, j] = j * skip_w
        bt[0, j] = 3

    w_norms = [w["norm"] for w in whisper_words]
    # Use a generous band if very large (> 750 words) to keep latency < 150ms
    band = max(m, n) if (n * m <= 450_000) else max(220, int(max(n, m) * 0.45))

    for i in range(1, n + 1):
        rn = ref_tokens[i - 1][3]
        center = int(i * m / n)
        j_lo = max(1, center - band)
        j_hi = min(m, center + band)
        prev_row = dp[i - 1]
        cur_row = dp[i]
        cur_bt = bt[i]
        for j in range(j_lo, j_hi + 1):
            wn = w_norms[j - 1]
            if rn == wn:
                sim = 1.0
            elif len(rn) >= 3 and len(wn) >= 3 and (rn.startswith(wn) or wn.startswith(rn)):
                sim = 0.85
            elif abs(len(rn) - len(wn)) <= 2 and rn[0] == wn[0]:
                r = SequenceMatcher(None, rn, wn).ratio()
                sim = r if r >= 0.72 else 0.0
            else:
                sim = 0.0

            s_diag = prev_row[j - 1] + (3.2 * sim - 0.85 if sim > 0 else -1.1)
            s_up = prev_row[j] + skip_ref
            s_left = cur_row[j - 1] + skip_w

            if s_diag >= s_up and s_diag >= s_left:
                cur_row[j] = s_diag
                cur_bt[j] = 1
            elif s_up >= s_left:
                cur_row[j] = s_up
                cur_bt[j] = 2
            else:
                cur_row[j] = s_left
                cur_bt[j] = 3

    # Traceback only genuine matches (sim >= 0.72)
    i, j = n, m
    line_matches: dict[int, list[tuple[int, dict[str, Any]]]] = {}
    while i > 0 or j > 0:
        move = int(bt[i, j])
        if move == 1 and i > 0 and j > 0:
            rn = ref_tokens[i - 1][3]
            wn = w_norms[j - 1]
            if _word_sim(rn, wn) >= 0.72:
                li, wi = ref_tokens[i - 1][0], ref_tokens[i - 1][1]
                line_matches.setdefault(li, []).append((wi, whisper_words[j - 1]))
            i -= 1
            j -= 1
        elif move == 2 and i > 0:
            i -= 1
        elif j > 0:
            j -= 1
        else:
            break

    # Extract anchored line timestamps
    n_lines = len(ref_lines)
    anchor_start: list[float | None] = [None] * n_lines
    anchor_end: list[float | None] = [None] * n_lines
    line_word_maps: list[dict[int, tuple[float, float]]] = [{} for _ in range(n_lines)]

    for li in range(n_lines):
        matches = sorted(line_matches.get(li, []), key=lambda x: x[0])
        if not matches:
            continue
        w_count = max(1, len(line_raw_words[li]))
        # Require at least 2 matched words (or 1 match on a short <=3-word line)
        if len(matches) >= 2 or (w_count <= 3 and len(matches) == 1):
            # Reject obviously exploded match spans (> 14s inside a single short line)
            span = matches[-1][1]["end"] - matches[0][1]["start"]
            if span > max(12.0, w_count * 1.6):
                # Keep tightest dense cluster around median time
                med_t = float(np.median([m_item[1]["start"] for m_item in matches]))
                matches = [m_item for m_item in matches if abs(m_item[1]["start"] - med_t) <= 5.0]
                if not matches:
                    continue

            first_wi, first_w = matches[0]
            last_wi, last_w = matches[-1]
            est_start = max(0.0, first_w["start"] - first_wi * 0.24)
            est_end = last_w["end"] + max(0, (w_count - 1 - last_wi)) * 0.22
            anchor_start[li] = round(est_start, 2)
            anchor_end[li] = round(max(est_start + 0.35, est_end), 2)
            for wi, ww in matches:
                line_word_maps[li][wi] = (ww["start"], ww["end"])

    # Enforce strict monotonic ordering across anchored lines (drop backward outliers)
    anchored_indices: list[int] = []
    last_t = -1.0
    for li in range(n_lines):
        st = anchor_start[li]
        if st is None:
            continue
        if st >= last_t - 0.15:
            if st < last_t:
                anchor_start[li] = round(last_t + 0.05, 2)
            last_t = float(anchor_start[li])
            anchored_indices.append(li)
        else:
            anchor_start[li] = None
            anchor_end[li] = None
            line_word_maps[li] = {}

    if not anchored_indices:
        return ref_lines, 0.0, 0.0

    # Detect live-skipped studio lines: if K unanchored studio lines sit inside a gap
    # between two anchored lines that is physically too short (< K * 1.25s) to sing them,
    # prune those unsung studio lines so timing stays 100% faithful to the live performance!
    pruned_indices: set[int] = set()
    for idx_pos in range(len(anchored_indices) - 1):
        prev_a = anchored_indices[idx_pos]
        next_a = anchored_indices[idx_pos + 1]
        k_gap = next_a - prev_a - 1
        if k_gap >= 1:
            t_prev_end = float(anchor_end[prev_a] or anchor_start[prev_a] or 0.0)
            t_next_st = float(anchor_start[next_a] or 0.0)
            avail_gap = t_next_st - t_prev_end
            if avail_gap < k_gap * 1.25:
                for drop_li in range(prev_a + 1, next_a):
                    pruned_indices.add(drop_li)

    # Piecewise-linear interpolation for any remaining unanchored lines
    orig_times = [float(ln.get("time") or 0.0) for ln in ref_lines]
    final_start = [0.0] * n_lines
    final_end = [0.0] * n_lines

    for li in range(n_lines):
        if li in pruned_indices:
            continue
        if anchor_start[li] is not None and anchor_end[li] is not None:
            final_start[li] = float(anchor_start[li])
            final_end[li] = float(anchor_end[li])
            continue

        # Find nearest anchor before & after
        prev_a = max((idx for idx in anchored_indices if idx < li), default=None)
        next_a = min((idx for idx in anchored_indices if idx > li), default=None)

        if prev_a is not None and next_a is not None:
            t0 = float(anchor_start[prev_a])  # type: ignore[arg-type]
            t1 = float(anchor_start[next_a])  # type: ignore[arg-type]
            if orig_synced and orig_times[next_a] > orig_times[prev_a] + 0.05:
                frac = (orig_times[li] - orig_times[prev_a]) / (orig_times[next_a] - orig_times[prev_a])
            else:
                frac = (li - prev_a) / (next_a - prev_a)
            frac = max(0.02, min(0.98, frac))
            st = t0 + frac * (t1 - t0)
        elif next_a is not None:
            t1 = float(anchor_start[next_a])  # type: ignore[arg-type]
            if orig_synced:
                dt = orig_times[next_a] - orig_times[li]
                st = max(0.0, t1 - dt)
            else:
                st = max(0.0, t1 - (next_a - li) * 2.8)
        elif prev_a is not None:
            t0 = float(anchor_start[prev_a])  # type: ignore[arg-type]
            if orig_synced:
                dt = orig_times[li] - orig_times[prev_a]
                st = min(duration - 0.5, t0 + dt)
            else:
                st = min(duration - 0.5, t0 + (li - prev_a) * 2.8)
        else:
            st = orig_times[li]

        final_start[li] = round(max(0.0, st), 2)
        final_end[li] = round(max(st + 0.8, st + 4.4), 2)

    # Smooth end times & build word-level karaoke timings for every kept line
    kept_indices = [li for li in range(n_lines) if li not in pruned_indices]
    aligned_lines: list[dict[str, Any]] = []
    for pos, li in enumerate(kept_indices):
        st = final_start[li]
        nxt_st = final_start[kept_indices[pos + 1]] if pos + 1 < len(kept_indices) else min(duration or (st + 5.0), st + 5.5)
        en = final_end[li]
        if pos + 1 < len(kept_indices) and en > nxt_st:
            en = max(st + 0.35, nxt_st - 0.04)
        en = round(max(st + 0.35, en), 2)

        raw_ws = line_raw_words[li]
        w_map = line_word_maps[li]
        word_entries: list[dict[str, Any]] = []
        if raw_ws:
            # Interpolate any unmatched words cleanly between matched anchor words inside the line
            k_count = len(raw_ws)
            for wi, rw in enumerate(raw_ws):
                if wi in w_map:
                    ws, we = w_map[wi]
                else:
                    # Find nearest matched word before/after inside this line
                    p_wi = max((k for k in w_map if k < wi), default=None)
                    n_wi = min((k for k in w_map if k > wi), default=None)
                    if p_wi is not None and n_wi is not None:
                        t_lo = w_map[p_wi][1]
                        t_hi = w_map[n_wi][0]
                        frac = (wi - p_wi) / (n_wi - p_wi)
                        span = max(0.08, t_hi - t_lo)
                        ws = t_lo + (frac - 0.5 / (n_wi - p_wi)) * span
                        we = t_lo + (frac + 0.5 / (n_wi - p_wi)) * span
                    elif n_wi is not None:
                        t_hi = w_map[n_wi][0]
                        frac_step = max(0.08, (t_hi - st) / max(1, n_wi))
                        ws = st + wi * frac_step
                        we = ws + frac_step
                    elif p_wi is not None:
                        t_lo = w_map[p_wi][1]
                        rem = max(1, k_count - 1 - p_wi)
                        frac_step = max(0.08, (en - t_lo) / rem)
                        ws = t_lo + (wi - p_wi - 1) * frac_step
                        we = ws + frac_step
                    else:
                        step = max(0.08, (en - st) / k_count)
                        ws = st + wi * step
                        we = ws + step
                ws = max(st, min(en, ws))
                we = max(ws + 0.05, min(en + 0.1, we))
                word_entries.append({
                    "word": rw,
                    "start": round(ws, 2),
                    "end": round(we, 2),
                })

        aligned_lines.append({
            "time": round(st, 2),
            "end": en,
            "text": ref_lines[li]["text"],
            "words": word_entries,
            "anchored": li in line_matches and anchor_start[li] is not None,
        })

    anchored_ratio = len(anchored_indices) / max(1, len(kept_indices))
    w_span = max(1.0, whisper_words[-1]["end"] - whisper_words[0]["start"])
    matched_span = (
        float(anchor_end[anchored_indices[-1]] or 0.0) - float(anchor_start[anchored_indices[0]] or 0.0)
    )
    vocal_coverage = max(0.0, min(1.0, matched_span / w_span))
    return aligned_lines, anchored_ratio, vocal_coverage


def _align_lines_with_vocal_rms_fallback(
    lines: list[dict[str, Any]],
    job_dir: Path,
    duration: float,
) -> tuple[list[dict[str, Any]], float]:
    """Offline fallback when Groq API is unavailable: cross-correlate LRC singing schedule with real vocal RMS."""
    sources = _resolve_vocal_sources(job_dir)
    if not sources or not lines:
        return lines, 0.0
    try:
        fps = 10
        rms, thresh = _compute_vocal_rms_envelope(sources[0][0], fps=fps)
        vocal_active = (rms >= thresh).astype(np.float32)
        n_frames = len(vocal_active)
        if n_frames < 50:
            return lines, 0.0

        # Build binary LRC activity curve
        lrc_curve = np.zeros(n_frames, dtype=np.float32)
        for i, ln in enumerate(lines):
            st = float(ln.get("time") or 0.0)
            nxt = float(lines[i + 1]["time"]) if i + 1 < len(lines) else min(duration, st + 4.0)
            en = min(nxt, st + 4.2)
            a = max(0, int(st * fps))
            b = min(n_frames, int(en * fps))
            if b > a:
                lrc_curve[a:b] = 1.0

        max_shift_frames = min(45 * fps, n_frames // 3)
        best_shift = 0
        best_score = -1e9
        for sh in range(-max_shift_frames, max_shift_frames + 1, 2):
            if sh >= 0:
                score = float(np.dot(vocal_active[sh:], lrc_curve[: n_frames - sh]))
            else:
                k = -sh
                score = float(np.dot(vocal_active[: n_frames - k], lrc_curve[k:]))
            # Slight preference for smaller shifts when scores tie
            score -= abs(sh) * 0.002
            if score > best_score:
                best_score = score
                best_shift = sh

        shift_sec = round(best_shift / fps, 2)
        if abs(shift_sec) < 0.25:
            return lines, 0.0
        shifted = []
        for ln in lines:
            st = round(max(0.0, float(ln["time"]) + shift_sec), 2)
            en = round(max(st + 0.4, float(ln.get("end") or (st + 3.0)) + shift_sec), 2)
            shifted.append({**ln, "time": st, "end": en})
        return shifted, shift_sec
    except Exception:
        return lines, 0.0


def _lines_to_lrc(lines: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"[{int(l['time'] // 60):02d}:{l['time'] % 60:05.2f}] {l['text']}"
        for l in lines
    )


def fetch_and_sync_lyrics(
    query: str,
    job_dir: Path | None = None,
    duration: float = 180.0,
    custom_lines: list[dict[str, Any]] | None = None,
    custom_orig_synced: bool = False,
    force_transcribe: bool = False,
) -> dict[str, Any]:
    """
    Full Studio-Grade Auto-Lyrics + Vocal-Stem Forced Alignment Pipeline.
    Always locks lyrics onto the ACTUAL singing voice in `job_dir/stems/vocals.wav`.
    """
    q = query.strip()

    # Step 1: Get reference lyrics (unless user provided custom lyrics to align)
    ref_hit: dict[str, Any] | None = None
    if custom_lines is not None:
        ref_hit = {
            "query": q,
            "source": "custom",
            "synced": custom_orig_synced,
            "lines": custom_lines,
            "raw": _lines_to_lrc(custom_lines),
        }
    elif q:
        for variant in _build_query_variants(q):
            ref_hit = _query_lrclib_once(variant, duration)
            if ref_hit:
                break
        if not ref_hit:
            ref_hit = _fetch_yt_captions_sync(clean_track_query(q))
        if not ref_hit:
            ref_hit = _fetch_ai_lyrics_sync(clean_track_query(q), duration)

    # Step 2 (Stage A): Silence-Aware Chunked Vocal-Stem Transcription (Groq Whisper Large V3, cached)
    whisper_words: list[dict[str, Any]] = []
    if job_dir and job_dir.exists():
        whisper_words = transcribe_vocal_chunks_groq(job_dir, duration=duration, force=force_transcribe)

    # Step 3: Forced Alignment (Stage A macro alignment + Stage B RTX 4050 MMS_FA 20ms phoneme refinement)
    if whisper_words:
        if ref_hit and ref_hit.get("lines"):
            aligned, anchor_ratio, coverage = align_lines_to_whisper_words(
                ref_hit["lines"],
                whisper_words,
                orig_synced=bool(ref_hit.get("synced")),
                duration=duration,
            )
            min_ratio = 0.18 if ref_hit.get("source") == "custom" else 0.30
            min_cov = 0.25 if ref_hit.get("source") == "custom" else 0.42
            if anchor_ratio >= min_ratio and coverage >= min_cov:
                mms_ok = False
                if job_dir and job_dir.exists():
                    aligned, mms_ok = refine_lines_with_mms_fa_gpu(job_dir, aligned)
                src_label = (
                    f"neural_mms_fa + {ref_hit['source']}" if mms_ok else f"vocal_aligned ({ref_hit['source']})"
                )
                return {
                    "version": LYRICS_SCHEMA_VERSION,
                    "query": q,
                    "source": src_label,
                    "vocal_synced": True,
                    "mms_refined": mms_ok,
                    "sync_confidence": round(min(1.0, anchor_ratio), 2),
                    "offset_sec": 0.0,
                    "track_name": ref_hit.get("track_name") or q,
                    "artist_name": ref_hit.get("artist_name") or "",
                    "synced": True,
                    "lines": aligned,
                    "raw": _lines_to_lrc(aligned),
                }

        # Reference lyrics didn't match this recording (e.g. live medley / rare Filipino worship / cover)
        # -> Emit exact chunked Whisper vocal-stem lines + refine with RTX 4050 MMS_FA!
        w_lines = _build_lines_from_whisper_words(whisper_words)
        if w_lines:
            mms_ok = False
            if job_dir and job_dir.exists():
                w_lines, mms_ok = refine_lines_with_mms_fa_gpu(job_dir, w_lines)
            return {
                "version": LYRICS_SCHEMA_VERSION,
                "query": q,
                "source": "neural_mms_fa (voice)" if mms_ok else "whisper_vocals",
                "vocal_synced": True,
                "mms_refined": mms_ok,
                "sync_confidence": 0.96,
                "offset_sec": 0.0,
                "track_name": q,
                "artist_name": "Direct Vocal Stem Neural Sync",
                "synced": True,
                "lines": w_lines,
                "raw": _lines_to_lrc(w_lines),
            }

    # Step 4: Offline GPU Fallback (no Groq key/internet) -> Local RTX 4050 MMS_FA global alignment -> VAD RMS
    if ref_hit and ref_hit.get("lines"):
        lines = ref_hit["lines"]
        if job_dir and job_dir.exists():
            mms_lines, mms_ok = full_song_mms_fa_align(job_dir, lines)
            if mms_ok:
                return {
                    "version": LYRICS_SCHEMA_VERSION,
                    "query": q,
                    "source": f"neural_mms_fa_offline ({ref_hit['source']})",
                    "vocal_synced": True,
                    "mms_refined": True,
                    "sync_confidence": 0.9,
                    "offset_sec": 0.0,
                    "track_name": ref_hit.get("track_name") or q,
                    "artist_name": ref_hit.get("artist_name") or "",
                    "synced": True,
                    "lines": mms_lines,
                    "raw": _lines_to_lrc(mms_lines),
                }
        shift_sec = 0.0
        if job_dir and job_dir.exists() and ref_hit.get("synced"):
            lines, shift_sec = _align_lines_with_vocal_rms_fallback(lines, job_dir, duration)
        return {
            "version": LYRICS_SCHEMA_VERSION,
            "query": q,
            "source": f"{ref_hit['source']} (vad {shift_sec:+.1f}s)" if abs(shift_sec) >= 0.25 else ref_hit["source"],
            "vocal_synced": abs(shift_sec) >= 0.25,
            "mms_refined": False,
            "sync_confidence": 0.6,
            "offset_sec": 0.0,
            "track_name": ref_hit.get("track_name") or q,
            "artist_name": ref_hit.get("artist_name") or "",
            "synced": bool(ref_hit.get("synced")),
            "lines": lines,
            "raw": _lines_to_lrc(lines) if ref_hit.get("synced") else ref_hit.get("raw", ""),
        }

    return {
        "version": LYRICS_SCHEMA_VERSION,
        "query": q,
        "source": "not_found",
        "vocal_synced": False,
        "offset_sec": 0.0,
        "synced": False,
        "lines": [],
        "raw": "",
    }


# Backwards-compatible alias
def fetch_lrclib_sync(query: str, duration: float = 180.0) -> dict[str, Any]:
    return fetch_and_sync_lyrics(query, job_dir=None, duration=duration)


def load_cached_lyrics(job_dir: Path) -> dict[str, Any] | None:
    p = job_dir / "lyrics.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_cached_lyrics(job_dir: Path, data: dict[str, Any]) -> None:
    (job_dir / "lyrics.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
