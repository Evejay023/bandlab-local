import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
SETLISTS_FILE = BASE_DIR / "setlists.json"
load_dotenv(BASE_DIR / ".env")

app = FastAPI(title="BandLab Local — Auto-Player & AI DJ", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

SEARCH_SEM = asyncio.Semaphore(4)
_ocr_engine = None


class ResolveRequest(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=35)
    candidates_per_song: int = Field(ge=1, le=5, default=4)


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


class CandidateGroup(BaseModel):
    query: str
    cleaned_query: str
    candidates: list[TrackResult] = Field(default_factory=list)


class SaveSetlistRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tracks: list[TrackResult] = Field(min_length=1)


class SavedSetlist(BaseModel):
    id: str
    name: str
    created_at: float
    tracks: list[TrackResult]


class AiDjRequest(BaseModel):
    mood: str = ""
    seed_tracks: list[str] = Field(default_factory=list)
    count: int = Field(ge=1, le=10, default=5)


class OcrResponse(BaseModel):
    raw_lines: list[str]
    songs: list[str]


MOOD_PLAYLIST_HINTS: dict[str, list[str]] = {
    "worship upbeat": [
        "Turn It Up Planetshakers",
        "Alive Hillsong Young & Free",
        "This Is Living Hillsong Young & Free",
        "Endless Praise Planetshakers",
        "Wake Hillsong Young & Free",
        "Echo Elevation Worship",
        "Praise Elevation Worship",
    ],
    "worship soaking": [
        "Dakilang Katapatan Arnel De Pano",
        "Goodness of God Bethel Music",
        "What A Beautiful Name Hillsong Worship",
        "Oceans Where Feet May Fail Hillsong United",
        "Way Maker Sinach",
        "Build My Life Pat Barrett",
        "Sukdulang Biyaya Musikatha",
    ],
    "opm acoustic": [
        "Kathang Isip Ben&Ben",
        "Leaves Ben&Ben",
        "Tadhana Up Dharma Down",
        "214 Rivermaya",
        "Eroplanong Papel December Avenue",
        "Mundo IV of Spades",
        "Paraluman Adie",
    ],
    "2000s soul & pop": [
        "Where Is The Love Black Eyed Peas",
        "If I Ain't Got You Alicia Keys",
        "Sunday Morning Maroon 5",
        "Gravity John Mayer",
        "Put Your Records On Corinne Bailey Rae",
        "Isn't She Lovely Stevie Wonder",
    ],
    "lofi chill": [
        "lofi hip hop chill beats instrumental",
        "jazzy lofi study beats piano",
        "neo soul guitar chill groove instrumental",
        "chillhop electric piano rhodes beat",
        "late night rain lofi chill",
    ],
    "rock practice": [
        "Smells Like Teen Spirit Nirvana",
        "Sweet Child O Mine Guns N Roses",
        "Creep Radiohead",
        "Yellow Coldplay",
        "Mr Brightside The Killers",
        "Iris Goo Goo Dolls",
    ],
}


def clean_song_query(raw: str) -> str:
    text = raw.strip()
    text = re.sub(r"^\s*(?:\d{1,2}[\.\)\-\:]|[\-\*\u2022])\s*", "", text)
    text = re.sub(
        r"\s*[\(\[]\s*(?:key\s+of\s+[a-g][#b]?m?|bpm\s*\d+|fast|slow|opener|closer|joyful|solemn)\s*[\)\]]\s*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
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


def _search_many_sync(query: str, count: int) -> list[TrackResult]:
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--flat-playlist",
        "--dump-single-json",
        "--no-warnings",
        "--skip-download",
        f"ytsearch{count}:{query}",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not res.stdout.strip():
        return []
    try:
        data = json.loads(res.stdout)
        entries = data.get("entries") or []
        out: list[TrackResult] = []
        for entry in entries:
            vid = entry.get("id")
            if not vid:
                continue
            dur = entry.get("duration")
            out.append(
                TrackResult(
                    query=query,
                    cleaned_query=query,
                    video_id=vid,
                    title=entry.get("title") or query,
                    channel=entry.get("channel") or entry.get("uploader") or "",
                    duration=int(dur) if dur else None,
                    thumbnail=entry.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                    url=f"https://www.youtube.com/watch?v={vid}",
                )
            )
        return out
    except Exception:
        return []


def _extract_songs_from_image_sync(image_bytes: bytes, suffix: str) -> OcrResponse:
    global _ocr_engine
    import io
    from PIL import Image, ImageOps  # type: ignore
    from rapidocr_onnxruntime import RapidOCR  # type: ignore

    if _ocr_engine is None:
        _ocr_engine = RapidOCR()

    # Upscale small/cropped screenshots & add white padding so table borders & small fonts read crisply!
    with Image.open(io.BytesIO(image_bytes)) as im:
        im = im.convert("RGB")
        w, h = im.size
        if w < 900 or h < 400:
            scale = max(2.0, min(4.0, 1000.0 / max(w, 1)))
            im = im.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        im = ImageOps.expand(im, border=24, fill="white")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".png") as tmp:
            im.save(tmp, format="PNG")
            tmp_path = Path(tmp.name)

    try:
        result, _ = _ocr_engine(str(tmp_path))
    finally:
        tmp_path.unlink(missing_ok=True)

    if not result:
        return OcrResponse(raw_lines=[], songs=[])

    # Sort detected text boxes top-to-bottom, then left-to-right, merging same-row fragments
    boxes = []
    for item in result:
        pts, text, conf = item[0], str(item[1]).strip(), float(item[2])
        if not text or conf < 0.45:
            continue
        ys = [p[1] for p in pts]
        xs = [p[0] for p in pts]
        y_mid = (min(ys) + max(ys)) / 2.0
        h = max(12.0, max(ys) - min(ys))
        boxes.append((y_mid, min(xs), h, text))

    boxes.sort(key=lambda b: (b[0], b[1]))
    merged_rows: list[list[tuple[float, float, float, str]]] = []
    for b in boxes:
        if not merged_rows:
            merged_rows.append([b])
            continue
        prev = merged_rows[-1][0]
        if abs(b[0] - prev[0]) <= max(prev[2], b[2]) * 0.65:
            merged_rows[-1].append(b)
        else:
            merged_rows.append([b])

    raw_lines = [
        " ".join(seg[3] for seg in sorted(row, key=lambda x: x[1])).strip()
        for row in merged_rows
    ]

    # Filter out obvious UI noise (timestamps like "3:45", battery %, dates, single chars, headers)
    noise_re = re.compile(
        r"^(?:\d{1,2}:\d{2}(?:\s*[ap]m)?|\d{1,3}%|sunday|monday|tuesday|wednesday|thursday|friday|saturday|lineup|setlist|songs?|playlist|worship\s+lineup|rehearsal|practice|key\s*:.*|bpm\s*:.*)$",
        re.IGNORECASE,
    )
    songs: list[str] = []
    seen = set()
    for line in raw_lines:
        cleaned = clean_song_query(line)
        if len(cleaned) < 3 or noise_re.match(cleaned):
            continue
        if cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            songs.append(cleaned)

    return OcrResponse(raw_lines=raw_lines, songs=songs[:30])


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
    return {"status": "ok", "service": "bandlab-auto-player", "ai_dj": True, "ocr": True}


@app.post("/api/resolve", response_model=list[TrackResult])
async def resolve_songs(req: ResolveRequest) -> list[TrackResult]:
    cleaned_inputs = [q.strip() for q in req.queries if q.strip()]
    if not cleaned_inputs:
        raise HTTPException(status_code=400, detail="Enter at least one song name.")
    results = await asyncio.gather(*[_resolve_one(q) for q in cleaned_inputs])
    return list(results)


async def _resolve_candidates_one(raw_query: str, per_song: int) -> CandidateGroup:
    cleaned = clean_song_query(raw_query)
    if not cleaned:
        return CandidateGroup(query=raw_query, cleaned_query="", candidates=[])
    direct_id = _extract_yt_id(cleaned)
    if direct_id:
        single = await _resolve_one(raw_query)
        return CandidateGroup(
            query=raw_query,
            cleaned_query=cleaned,
            candidates=[single] if single.video_id else [],
        )
    async with SEARCH_SEM:
        cands = await asyncio.to_thread(_search_many_sync, cleaned, per_song)
    return CandidateGroup(query=raw_query, cleaned_query=cleaned, candidates=cands)


@app.post("/api/resolve-candidates", response_model=list[CandidateGroup])
async def resolve_song_candidates(req: ResolveRequest) -> list[CandidateGroup]:
    cleaned_inputs = [q.strip() for q in req.queries if q.strip()]
    if not cleaned_inputs:
        raise HTTPException(status_code=400, detail="Enter at least one song name.")
    groups = await asyncio.gather(
        *[_resolve_candidates_one(q, req.candidates_per_song) for q in cleaned_inputs]
    )
    return list(groups)


@app.post("/api/ocr-image", response_model=OcrResponse)
async def ocr_image(file: UploadFile = File(...)) -> OcrResponse:
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty image file.")
    suffix = Path(file.filename or "image.png").suffix.lower() or ".png"
    try:
        return await asyncio.to_thread(_extract_songs_from_image_sync, data, suffix)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OCR failed: {exc}")


@app.post("/api/ai-dj", response_model=list[TrackResult])
async def ai_dj_suggest(req: AiDjRequest) -> list[TrackResult]:
    mood_key = req.mood.strip().lower()
    existing_lower = {s.lower() for s in req.seed_tracks}

    # 1. Preset mood match -> pick curated fresh picks not already in queue
    if mood_key in MOOD_PLAYLIST_HINTS:
        candidates = [
            s for s in MOOD_PLAYLIST_HINTS[mood_key]
            if not any(s.lower()[:12] in ex for ex in existing_lower)
        ][: req.count]
        if candidates:
            resolved = await asyncio.gather(*[_resolve_one(q) for q in candidates])
            return [r for r in resolved if r.video_id]

    # 2. Custom mood or "Match Current Queue" -> smart YouTube multi-search
    if req.mood.strip():
        search_q = f"{req.mood.strip()} song music"
    elif req.seed_tracks:
        seed = clean_song_query(req.seed_tracks[-1])
        search_q = f"songs like {seed} music"
    else:
        search_q = "acoustic worship band practice songs"

    results = await asyncio.to_thread(_search_many_sync, search_q, min(12, req.count + 4))
    deduped: list[TrackResult] = []
    seen_ids = set()
    for r in results:
        if not r.video_id or r.video_id in seen_ids:
            continue
        if any(r.title.lower()[:14] in ex or ex[:14] in r.title.lower() for ex in existing_lower):
            continue
        seen_ids.add(r.video_id)
        deduped.append(r)
        if len(deduped) >= req.count:
            break
    return deduped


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
