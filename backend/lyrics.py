"""
BandLab Local — Automatic Multi-Tier Synced Lyrics Engine.
Tier 1: LRCLIB multi-variant search (exact millisecond-synced .lrc)
Tier 2: YouTube timed captions via yt-dlp (great for Filipino worship & live church songs!)
Tier 3: Neon Bot Cloud AI lyrics fallback (Groq/Gemini/OpenRouter via ai_copilot/.env)
Cached automatically in backend/jobs/{job_id}/lyrics.json.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

LRC_LINE_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)")
VTT_TIME_RE = re.compile(r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})")


def clean_track_query(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"[\[\(].*?[\]\)]", " ", name)
    name = re.sub(
        r"\b(official|lyric|lyrics|video|audio|hd|4k|live|cover|mv|remastered|full\s+song|album\s+launching\s+concert)\b",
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
    # Split on " - ", " + ", " | " to try main song title + artist combos
    parts = [p.strip() for p in re.split(r"\s*[-|+]\s*", base) if p.strip()]
    if len(parts) >= 2:
        variants.append(f"{parts[0]} {parts[1]}")
        variants.append(parts[0])
    # Also strip trailing "worship" if needed
    no_w = re.sub(r"\bworship\b", "", base, flags=re.IGNORECASE).strip()
    if no_w and no_w not in variants:
        variants.append(no_w)
    # Deduplicate preserving order
    seen: set[str] = set()
    out: list[str] = []
    for v in variants:
        k = v.lower().strip()
        if len(k) >= 3 and k not in seen:
            seen.add(k)
            out.append(v.strip())
    return out[:4]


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
        return lines, True

    plain = [ln.strip() for ln in lrc_text.splitlines() if ln.strip() and not ln.strip().startswith("[")]
    if not plain:
        return [], False
    usable = max(20.0, (duration or 180.0) * 0.86)
    start_offset = (duration or 180.0) * 0.07
    step = usable / max(1, len(plain))
    distributed = [
        {"time": round(start_offset + i * step, 2), "text": txt}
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
        lines.append({"time": ts, "text": txt})
    return lines


def _fetch_yt_captions_sync(query: str) -> dict[str, Any] | None:
    """Tier 2: Grab real timed YouTube captions (ideal for Filipino worship & live songs!)."""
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
    """Tier 3: Use configured Neon Bot Free Cloud AI (Groq/Gemini) if LRCLIB & YT captions miss."""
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


def fetch_lrclib_sync(query: str, duration: float = 180.0) -> dict[str, Any]:
    """Full 3-tier automatic lyrics pipeline: LRCLIB -> YouTube Captions -> Cloud AI."""
    q = query.strip()
    if not q:
        return {"query": q, "source": "none", "synced": False, "lines": [], "raw": ""}

    # Tier 1: LRCLIB across smart cleaned query variants
    for variant in _build_query_variants(q):
        hit = _query_lrclib_once(variant, duration)
        if hit:
            return hit

    # Tier 2: YouTube timed captions
    yt_hit = _fetch_yt_captions_sync(clean_track_query(q))
    if yt_hit:
        return yt_hit

    # Tier 3: Configured Cloud AI fallback
    ai_hit = _fetch_ai_lyrics_sync(clean_track_query(q), duration)
    if ai_hit:
        return ai_hit

    return {"query": q, "source": "not_found", "synced": False, "lines": [], "raw": ""}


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
