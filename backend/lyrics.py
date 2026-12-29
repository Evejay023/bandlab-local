"""
BandLab Local — Synced Lyrics Lookup & Local Cache (LRCLIB + Custom LRC/Text).
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

LRC_LINE_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?\]\s*(.*)")


def clean_track_query(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"[\[\(].*?[\]\)]", " ", name)
    name = re.sub(r"\b(official|lyric|lyrics|video|audio|hd|4k|live|worship|cover|mv|remastered)\b", " ", name, flags=re.IGNORECASE)
    name = re.sub(r"[|_]+", " ", name)
    name = re.sub(r"\s+", " ", name).strip(" -")
    return name or Path(filename).stem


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

    # Fallback: plain text -> evenly distributed across song duration (leaving 5% intro/outro)
    plain = [ln.strip() for ln in lrc_text.splitlines() if ln.strip()]
    if not plain:
        return [], False
    usable = max(20.0, (duration or 180.0) * 0.88)
    start_offset = (duration or 180.0) * 0.06
    step = usable / max(1, len(plain))
    distributed = [
        {"time": round(start_offset + i * step, 2), "text": txt}
        for i, txt in enumerate(plain)
    ]
    return distributed, False


def fetch_lrclib_sync(query: str, duration: float = 180.0) -> dict[str, Any]:
    q = query.strip()
    if not q:
        return {"query": q, "source": "none", "synced": False, "lines": [], "raw": ""}

    url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": q})
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "BandLabLocal/1.0 (https://github.com/Evejay023/bandlab-local)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            items = json.loads(resp.read().decode("utf-8"))
        if not isinstance(items, list) or not items:
            return {"query": q, "source": "not_found", "synced": False, "lines": [], "raw": ""}

        # Prefer syncedLyrics with closest duration
        def score_item(it: dict[str, Any]) -> tuple[int, float]:
            has_sync = 1 if it.get("syncedLyrics") else 0
            dur = float(it.get("duration") or 0)
            dur_diff = abs(dur - duration) if (dur > 0 and duration > 0) else 999.0
            return (has_sync, -dur_diff)

        best = max(items[:10], key=score_item)
        raw_lrc = best.get("syncedLyrics") or best.get("plainLyrics") or ""
        lines, is_synced = parse_lrc(raw_lrc, duration)
        return {
            "query": q,
            "source": "lrclib",
            "track_name": best.get("trackName") or "",
            "artist_name": best.get("artistName") or "",
            "synced": is_synced,
            "lines": lines,
            "raw": raw_lrc,
        }
    except Exception as exc:
        return {"query": q, "source": "error", "error": str(exc), "synced": False, "lines": [], "raw": ""}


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
