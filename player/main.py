import asyncio
import json
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
SETLISTS_FILE = BASE_DIR / "setlists.json"

app = FastAPI(title="BandLab Local — Auto-Player", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

SEARCH_SEM = asyncio.Semaphore(4)


class ResolveRequest(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=35)


class TrackResult(BaseModel):
    query: str
    cleaned_query: str
    video_id: Optional[str] = None
    title: str
    channel: str = ""
    duration: Optional[int] = None
    thumbnail: str = ""
    url: str = ""
    error: Optional[str] = None


class SaveSetlistRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tracks: list[TrackResult] = Field(min_length=1)


class SavedSetlist(BaseModel):
    id: str
    name: str
    created_at: float
    tracks: list[TrackResult]


def clean_song_query(raw: str) -> str:
    text = raw.strip()
    # Strip leading bullets/numbers like "1.", "2)", "03 - ", "- ", "• "
    text = re.sub(r"^\s*(?:\d{1,2}[\.\)\-\:]|[\-\*\u2022])\s*", "", text)
    # Strip trailing rehearsal notes like "(key of G)", "(fast)", "[intro]"
    text = re.sub(r"\s*[\(\[]\s*(?:key\s+of\s+[a-g][#b]?m?|bpm\s*\d+|fast|slow|opener|closer)\s*[\)\]]\s*$", "", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def _extract_yt_id(text: str) -> Optional[str]:
    m = re.search(r"(?:v=|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})", text)
    return m.group(1) if m else None


def _resolve_one_sync(raw_query: str) -> TrackResult:
    cleaned = clean_song_query(raw_query)
    if not cleaned:
        return TrackResult(query=raw_query, cleaned_query="", title=raw_query, error="Empty query")

    direct_id = _extract_yt_id(cleaned)
    target = f"https://www.youtube.com/watch?v={direct_id}" if direct_id else f"ytsearch1:{cleaned}"

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--flat-playlist",
        "--dump-single-json",
        "--no-warnings",
        "--skip-download",
        target,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not res.stdout.strip():
        err = (res.stderr or "Could not find song").strip().splitlines()[-1]
        return TrackResult(query=raw_query, cleaned_query=cleaned, title=cleaned, error=err)

    try:
        data = json.loads(res.stdout)
        entry = data["entries"][0] if isinstance(data.get("entries"), list) and data["entries"] else data
        vid = entry.get("id") or direct_id
        if not vid:
            return TrackResult(query=raw_query, cleaned_query=cleaned, title=cleaned, error="No video match found")
        thumb = entry.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        dur = entry.get("duration")
        return TrackResult(
            query=raw_query,
            cleaned_query=cleaned,
            video_id=vid,
            title=entry.get("title") or cleaned,
            channel=entry.get("channel") or entry.get("uploader") or "",
            duration=int(dur) if dur else None,
            thumbnail=thumb,
            url=f"https://www.youtube.com/watch?v={vid}",
        )
    except Exception as exc:
        return TrackResult(query=raw_query, cleaned_query=cleaned, title=cleaned, error=str(exc))


async def _resolve_one(raw_query: str) -> TrackResult:
    async with SEARCH_SEM:
        return await asyncio.to_thread(_resolve_one_sync, raw_query)


def _load_setlists() -> list[SavedSetlist]:
    if not SETLISTS_FILE.exists():
        return []
    try:
        raw = json.loads(SETLISTS_FILE.read_text(encoding="utf-8"))
        return [SavedSetlist.model_validate(item) for item in raw]
    except Exception:
        return []


def _save_setlists(items: list[SavedSetlist]) -> None:
    SETLISTS_FILE.write_text(
        json.dumps([i.model_dump() for i in items], indent=2),
        encoding="utf-8",
    )


@app.get("/", response_class=HTMLResponse)
async def serve_ui() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html", media_type="text/html")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "bandlab-auto-player"}


@app.post("/api/resolve", response_model=list[TrackResult])
async def resolve_songs(req: ResolveRequest) -> list[TrackResult]:
    cleaned_inputs = [q.strip() for q in req.queries if q.strip()]
    if not cleaned_inputs:
        raise HTTPException(status_code=400, detail="Enter at least one song name.")
    results = await asyncio.gather(*[_resolve_one(q) for q in cleaned_inputs])
    return list(results)


@app.get("/api/setlists", response_model=list[SavedSetlist])
async def get_setlists() -> list[SavedSetlist]:
    return sorted(_load_setlists(), key=lambda s: s.created_at, reverse=True)


@app.post("/api/setlists", response_model=SavedSetlist)
async def save_setlist(req: SaveSetlistRequest) -> SavedSetlist:
    items = _load_setlists()
    sl = SavedSetlist(
        id=uuid.uuid4().hex[:8],
        name=req.name.strip(),
        created_at=time.time(),
        tracks=req.tracks,
    )
    items.insert(0, sl)
    _save_setlists(items[:30])
    return sl


@app.delete("/api/setlists/{setlist_id}")
async def delete_setlist(setlist_id: str):
    items = [s for s in _load_setlists() if s.id != setlist_id]
    _save_setlists(items)
    return {"status": "deleted", "id": setlist_id}
