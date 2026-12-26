import asyncio
import json
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
HOME_DIR = Path.home()
DEFAULT_MUSIC_DIR = HOME_DIR / "Desktop" / "Music"
DEFAULT_DOWNLOADS_DIR = HOME_DIR / "Downloads"
DEFAULT_MUSIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="BandLab Local — Media Downloader", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class InspectRequest(BaseModel):
    url: str


class InspectResponse(BaseModel):
    title: str
    uploader: Optional[str] = None
    duration: Optional[int] = None
    thumbnail: Optional[str] = None
    webpage_url: str
    video_heights: list[int] = Field(default_factory=list)


class DownloadRequest(BaseModel):
    url: str
    media_type: Literal["audio", "video"] = "audio"
    audio_format: Literal["mp3", "wav", "m4a", "flac"] = "mp3"
    audio_bitrate: Literal["320", "256", "192", "128"] = "320"
    video_quality: Literal["best", "1080", "720", "480", "360"] = "1080"
    destination: Literal["music", "downloads", "custom"] = "music"
    custom_dir: Optional[str] = None


class BatchDownloadRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=25)
    media_type: Literal["audio", "video"] = "audio"
    audio_format: Literal["mp3", "wav", "m4a", "flac"] = "mp3"
    audio_bitrate: Literal["320", "256", "192", "128"] = "320"
    video_quality: Literal["best", "1080", "720", "480", "360"] = "1080"
    destination: Literal["music", "downloads", "custom"] = "music"
    custom_dir: Optional[str] = None


class DownloadJob(BaseModel):
    job_id: str
    url: str
    title: str = "Fetching info…"
    media_type: str
    quality_label: str
    save_dir: str
    status: Literal["queued", "downloading", "converting", "done", "error"] = "queued"
    progress: float = 0.0
    speed: str = ""
    eta: str = ""
    output_file: Optional[str] = None
    error: Optional[str] = None
    created_at: float = 0.0


JOBS: dict[str, DownloadJob] = {}
DOWNLOAD_SEMAPHORE = asyncio.Semaphore(3)


async def _run_download_queued(job: DownloadJob, req: DownloadRequest) -> None:
    async with DOWNLOAD_SEMAPHORE:
        await asyncio.to_thread(_run_download_sync, job, req)


def _resolve_save_dir(dest: str, custom_dir: Optional[str]) -> Path:
    if dest == "downloads":
        target = DEFAULT_DOWNLOADS_DIR
    elif dest == "custom" and custom_dir and custom_dir.strip():
        target = Path(custom_dir.strip().strip('"').strip("'")).expanduser()
    else:
        target = DEFAULT_MUSIC_DIR
    target.mkdir(parents=True, exist_ok=True)
    return target


def _inspect_sync(url: str) -> InspectResponse:
    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--dump-single-json",
        "--no-playlist",
        "--no-warnings",
        "--js-runtimes",
        "node",
        "--force-ipv4",
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        err = (res.stderr or res.stdout or "Failed to inspect URL").strip()
        raise RuntimeError(err.splitlines()[-1] if err else "Failed to inspect URL")

    info = json.loads(res.stdout)
    heights = sorted(
        {
            int(f["height"])
            for f in info.get("formats", [])
            if f.get("vcodec") not in (None, "none") and f.get("height")
        },
        reverse=True,
    )
    return InspectResponse(
        title=info.get("title") or "Untitled Media",
        uploader=info.get("uploader") or info.get("channel"),
        duration=int(info["duration"]) if info.get("duration") else None,
        thumbnail=info.get("thumbnail"),
        webpage_url=info.get("webpage_url") or url,
        video_heights=heights,
    )


def _run_download_sync(job: DownloadJob, req: DownloadRequest) -> None:
    save_dir = Path(job.save_dir)
    out_template = str(save_dir / "%(title)s.%(ext)s")

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--newline",
        "--progress",
        "--windows-filenames",
        "--js-runtimes",
        "node",
        "--force-ipv4",
        "-o",
        out_template,
    ]

    if req.media_type == "audio":
        cmd.extend(["-f", "bestaudio/best", "-x", "--audio-format", req.audio_format])
        if req.audio_format in ("mp3", "m4a"):
            cmd.extend(["--audio-quality", f"{req.audio_bitrate}K"])
        else:
            cmd.extend(["--audio-quality", "0"])
    else:
        if req.video_quality == "best":
            fmt = "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
        else:
            h = req.video_quality
            fmt = f"bestvideo[height<={h}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={h}]+bestaudio/best[height<={h}]/best"
        cmd.extend(["-f", fmt, "--merge-output-format", "mp4"])

    cmd.append(req.url)

    job.status = "downloading"
    pct_re = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%(?:.*?at\s+(\S+))?(?:.*?ETA\s+(\S+))?")
    dest_re = re.compile(r"Destination:\s+(.+)$")
    merge_re = re.compile(r'Merging formats into "(.+)"')

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    lines: list[str] = []
    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.strip()
        if not line:
            continue
        lines.append(line)

        m = pct_re.search(line)
        if m:
            job.progress = min(99.0, float(m.group(1)))
            if m.group(2):
                job.speed = m.group(2)
            if m.group(3):
                job.eta = m.group(3)
            continue

        if "[ExtractAudio]" in line or "[Merger]" in line or "[FFmpeg" in line:
            job.status = "converting"
            job.progress = max(job.progress, 95.0)

        dm = dest_re.search(line)
        if dm:
            p = Path(dm.group(1).strip())
            job.output_file = p.name
            if job.title == "Fetching info…":
                job.title = p.stem

        mm = merge_re.search(line)
        if mm:
            p = Path(mm.group(1).strip())
            job.output_file = p.name
            job.title = p.stem

    proc.wait()
    if proc.returncode != 0:
        err_tail = next((l for l in reversed(lines) if "ERROR:" in l), lines[-1] if lines else "Download failed")
        job.status = "error"
        job.error = err_tail
        return

    job.progress = 100.0
    job.speed = ""
    job.eta = ""
    job.status = "done"


@app.get("/", response_class=HTMLResponse)
async def serve_ui() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html", media_type="text/html")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "music_dir": str(DEFAULT_MUSIC_DIR),
        "downloads_dir": str(DEFAULT_DOWNLOADS_DIR),
    }


@app.post("/api/inspect", response_model=InspectResponse)
async def inspect_url(req: InspectRequest) -> InspectResponse:
    url = req.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Please enter a valid http/https URL.")
    try:
        return await asyncio.to_thread(_inspect_sync, url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/download", response_model=DownloadJob, status_code=202)
async def start_download(req: DownloadRequest) -> DownloadJob:
    url = req.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Please enter a valid http/https URL.")

    save_dir = _resolve_save_dir(req.destination, req.custom_dir)
    quality_label = (
        f"{req.audio_format.upper()} · {req.audio_bitrate} kbps"
        if req.media_type == "audio" and req.audio_format in ("mp3", "m4a")
        else (f"{req.audio_format.upper()} · Lossless" if req.media_type == "audio" else f"MP4 · {req.video_quality}p" if req.video_quality != "best" else "MP4 · Best")
    )

    job_id = uuid.uuid4().hex[:10]
    job = DownloadJob(
        job_id=job_id,
        url=url,
        media_type=req.media_type,
        quality_label=quality_label,
        save_dir=str(save_dir),
        created_at=time.time(),
    )
    JOBS[job_id] = job
    asyncio.create_task(_run_download_queued(job, req))
    return job


@app.post("/api/download/batch", response_model=list[DownloadJob], status_code=202)
async def start_batch_download(req: BatchDownloadRequest) -> list[DownloadJob]:
    valid_urls = [u.strip() for u in req.urls if u.strip().startswith(("http://", "https://"))]
    if not valid_urls:
        raise HTTPException(status_code=400, detail="Please provide at least one valid http/https URL.")

    save_dir = _resolve_save_dir(req.destination, req.custom_dir)
    quality_label = (
        f"{req.audio_format.upper()} · {req.audio_bitrate} kbps"
        if req.media_type == "audio" and req.audio_format in ("mp3", "m4a")
        else (f"{req.audio_format.upper()} · Lossless" if req.media_type == "audio" else f"MP4 · {req.video_quality}p" if req.video_quality != "best" else "MP4 · Best")
    )

    created: list[DownloadJob] = []
    now = time.time()
    for idx, url in enumerate(valid_urls):
        job_id = uuid.uuid4().hex[:10]
        single_req = DownloadRequest(
            url=url,
            media_type=req.media_type,
            audio_format=req.audio_format,
            audio_bitrate=req.audio_bitrate,
            video_quality=req.video_quality,
            destination=req.destination,
            custom_dir=req.custom_dir,
        )
        job = DownloadJob(
            job_id=job_id,
            url=url,
            title=url,
            media_type=req.media_type,
            quality_label=quality_label,
            save_dir=str(save_dir),
            created_at=now + idx * 0.001,
        )
        JOBS[job_id] = job
        asyncio.create_task(_run_download_queued(job, single_req))
        created.append(job)
    return created


@app.post("/api/downloads/clear")
async def clear_finished_downloads():
    for jid in [k for k, v in JOBS.items() if v.status in ("done", "error")]:
        JOBS.pop(jid, None)
    return {"status": "cleared"}


@app.get("/api/downloads", response_model=list[DownloadJob])
async def list_downloads() -> list[DownloadJob]:
    return sorted(JOBS.values(), key=lambda j: j.created_at, reverse=True)[:40]


# Optional local-only private Director Mode module (gitignored, never pushed to public GitHub)
try:
    from director_private.director_engine import build_director_router  # type: ignore

    app.include_router(
        build_director_router(JOBS, DOWNLOAD_SEMAPHORE, _resolve_save_dir, DownloadJob)
    )
except ImportError:
    @app.get("/api/director/status")
    async def director_status_unavailable():
        return {"available": False, "authenticated": False}
