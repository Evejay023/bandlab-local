import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Literal, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
HOME_DIR = Path.home()
DEFAULT_MUSIC_DIR = HOME_DIR / "Desktop" / "Music"
DEFAULT_DOWNLOADS_DIR = HOME_DIR / "Downloads"
DEFAULT_MUSIC_DIR.mkdir(parents=True, exist_ok=True)

try:
    from pytubefix import YouTube as PyTubeFixYT  # type: ignore
except ImportError:
    PyTubeFixYT = None

try:
    from pytube import YouTube as PyTubeLegacyYT  # type: ignore
except ImportError:
    PyTubeLegacyYT = None

app = FastAPI(title="BandLab Local — Media Downloader", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

EngineChoice = Literal["auto", "pytube", "ytdlp"]


class InspectRequest(BaseModel):
    url: str
    engine: EngineChoice = "auto"


class InspectResponse(BaseModel):
    title: str
    uploader: Optional[str] = None
    duration: Optional[int] = None
    thumbnail: Optional[str] = None
    webpage_url: str
    video_heights: list[int] = Field(default_factory=list)
    engine_used: str = "PyTube"


class DownloadRequest(BaseModel):
    url: str
    engine: EngineChoice = "auto"
    media_type: Literal["audio", "video"] = "audio"
    audio_format: Literal["mp3", "wav", "m4a", "flac"] = "mp3"
    audio_bitrate: Literal["320", "256", "192", "128"] = "320"
    video_quality: Literal["best", "2160", "1440", "1080", "720", "480", "360"] = "1080"
    destination: Literal["music", "downloads", "custom"] = "music"
    custom_dir: Optional[str] = None


class BatchDownloadRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=25)
    engine: EngineChoice = "auto"
    media_type: Literal["audio", "video"] = "audio"
    audio_format: Literal["mp3", "wav", "m4a", "flac"] = "mp3"
    audio_bitrate: Literal["320", "256", "192", "128"] = "320"
    video_quality: Literal["best", "2160", "1440", "1080", "720", "480", "360"] = "1080"
    destination: Literal["music", "downloads", "custom"] = "music"
    custom_dir: Optional[str] = None


class DownloadJob(BaseModel):
    job_id: str
    url: str
    title: str = "Fetching info…"
    media_type: str
    quality_label: str
    save_dir: str
    engine_used: str = ""
    status: Literal["queued", "downloading", "converting", "done", "error"] = "queued"
    progress: float = 0.0
    speed: str = ""
    eta: str = ""
    output_file: Optional[str] = None
    error: Optional[str] = None
    created_at: float = 0.0


JOBS: dict[str, DownloadJob] = {}
DOWNLOAD_SEMAPHORE = asyncio.Semaphore(3)


def _is_youtube_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    return host in ("youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com") or host.endswith(".youtube.com")


def _safe_filename(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "", (title or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return (cleaned[:140] or f"media_{uuid.uuid4().hex[:6]}").strip()


def _unique_dest_path(save_dir: Path, stem: str, ext: str) -> Path:
    base = save_dir / f"{stem}.{ext}"
    if not base.exists():
        return base
    for i in range(2, 100):
        cand = save_dir / f"{stem} ({i}).{ext}"
        if not cand.exists():
            return cand
    return save_dir / f"{stem}_{uuid.uuid4().hex[:5]}.{ext}"


def _fmt_speed(bps: float) -> str:
    if bps <= 0:
        return ""
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.1f} MB/s"
    return f"{bps / 1024:.0f} KB/s"


def _fmt_eta(sec: float) -> str:
    if sec <= 0 or sec > 36000:
        return ""
    s = int(round(sec))
    return f"{s // 60}:{s % 60:02d}"


def _open_pytube_client(url: str, on_progress: Any = None) -> tuple[Any, str]:
    """Open a working PyTube instance (tries PyTubeFix modern clients first, then legacy pytube)."""
    last_err: Exception | None = None
    if PyTubeFixYT is not None:
        # Try default client first (fastest), then ANDROID / WEB / IOS fallbacks
        for client in (None, "ANDROID", "WEB", "IOS"):
            try:
                kwargs: dict[str, Any] = {}
                if client is not None:
                    kwargs["client"] = client
                if on_progress is not None:
                    kwargs["on_progress_callback"] = on_progress
                yt = PyTubeFixYT(url, **kwargs)
                _ = yt.streams  # force manifest fetch to confirm this client works
                return yt, "PyTube"
            except Exception as exc:
                last_err = exc
                continue
    if PyTubeLegacyYT is not None:
        try:
            kwargs = {"on_progress_callback": on_progress} if on_progress is not None else {}
            yt = PyTubeLegacyYT(url, **kwargs)
            _ = yt.streams
            return yt, "PyTube"
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"PyTube could not load stream: {last_err or 'pytubefix not installed'}")


def _inspect_pytube_sync(url: str) -> InspectResponse:
    yt, eng = _open_pytube_client(url)
    heights: set[int] = set()
    for st in yt.streams.filter(only_video=True):
        if st.resolution and st.resolution.endswith("p"):
            try:
                heights.add(int(st.resolution[:-1]))
            except ValueError:
                pass
    if not heights:
        for st in yt.streams.filter(progressive=True):
            if st.resolution and st.resolution.endswith("p"):
                try:
                    heights.add(int(st.resolution[:-1]))
                except ValueError:
                    pass
    return InspectResponse(
        title=yt.title or "Untitled Media",
        uploader=yt.author or None,
        duration=int(yt.length) if getattr(yt, "length", None) else None,
        thumbnail=getattr(yt, "thumbnail_url", None),
        webpage_url=getattr(yt, "watch_url", None) or url,
        video_heights=sorted(heights, reverse=True),
        engine_used=eng,
    )


def _inspect_ytdlp_sync(url: str) -> InspectResponse:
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
        engine_used="yt-dlp",
    )


def _inspect_sync(url: str, engine: EngineChoice = "auto") -> InspectResponse:
    is_yt = _is_youtube_url(url)
    if engine == "pytube":
        if not is_yt:
            raise RuntimeError("PyTube only supports YouTube URLs. Switch Engine to Auto or yt-dlp for other sites.")
        return _inspect_pytube_sync(url)
    if engine == "ytdlp":
        return _inspect_ytdlp_sync(url)
    # Auto: try PyTube first for YouTube links (~0.9s), fallback to yt-dlp
    if is_yt and (PyTubeFixYT is not None or PyTubeLegacyYT is not None):
        try:
            return _inspect_pytube_sync(url)
        except Exception:
            pass
    return _inspect_ytdlp_sync(url)


def _download_pytube_sync(job: DownloadJob, req: DownloadRequest) -> None:
    if not _is_youtube_url(req.url):
        raise RuntimeError("PyTube engine only supports YouTube URLs.")

    save_dir = Path(job.save_dir)
    job.engine_used = "PyTube"
    job.status = "downloading"
    job.progress = 1.0

    # Progress tracker supporting single-stream (audio) and 2-stage (video + audio) downloads
    phase_start = 0.0
    phase_span = 88.0
    dl_t0 = time.time()

    def on_progress(stream: Any, _chunk: bytes, bytes_remaining: int) -> None:
        total = int(getattr(stream, "filesize", 0) or 0)
        if total <= 0:
            return
        done = max(0, total - bytes_remaining)
        frac = done / total
        job.progress = round(min(92.0, phase_start + frac * phase_span), 1)
        elapsed = max(0.05, time.time() - dl_t0)
        bps = done / elapsed
        job.speed = _fmt_speed(bps)
        job.eta = _fmt_eta(bytes_remaining / max(bps, 1.0))

    yt, eng = _open_pytube_client(req.url, on_progress=on_progress)
    job.engine_used = eng
    title = yt.title or "Untitled Media"
    job.title = title
    safe_stem = _safe_filename(title)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)

        if req.media_type == "audio":
            stream = (
                yt.streams.filter(only_audio=True).order_by("abr").desc().first()
                or yt.streams.get_audio_only()
            )
            if stream is None:
                raise RuntimeError("No audio stream found via PyTube.")

            dl_t0 = time.time()
            raw_path = Path(stream.download(output_path=str(tmp_dir), filename_prefix="raw_"))

            job.status = "converting"
            job.progress = 93.0
            job.speed = ""
            job.eta = ""

            dest_path = _unique_dest_path(save_dir, safe_stem, req.audio_format)
            cmd = ["ffmpeg", "-y", "-i", str(raw_path), "-vn"]
            if req.audio_format == "mp3":
                cmd.extend(["-c:a", "libmp3lame", "-b:a", f"{req.audio_bitrate}k"])
            elif req.audio_format == "m4a":
                cmd.extend(["-c:a", "aac", "-b:a", f"{req.audio_bitrate}k"])
            elif req.audio_format == "wav":
                cmd.extend(["-c:a", "pcm_s16le", "-ar", "44100"])
            elif req.audio_format == "flac":
                cmd.extend(["-c:a", "flac"])
            cmd.append(str(dest_path))

            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode != 0 or not dest_path.exists():
                raise RuntimeError(f"FFmpeg audio conversion failed: {(res.stderr or '')[-300:]}")
            job.output_file = dest_path.name
        else:
            # Video (MP4): pick best adaptive video stream <= requested height + best audio stream
            max_h = 99999 if req.video_quality == "best" else int(req.video_quality)

            def _res_num(s: Any) -> int:
                r = getattr(s, "resolution", None) or ""
                return int(r[:-1]) if r.endswith("p") and r[:-1].isdigit() else 0

            adaptive_vids = list(yt.streams.filter(adaptive=True, only_video=True))
            # Prefer MP4 (H.264) when matching resolution for fast lossless stream copy
            eligible = [s for s in adaptive_vids if 0 < _res_num(s) <= max_h]
            if not eligible and adaptive_vids:
                eligible = adaptive_vids
            eligible.sort(
                key=lambda s: (_res_num(s), 1 if (getattr(s, "subtype", "") == "mp4") else 0, int(getattr(s, "fps", 0) or 0)),
                reverse=True,
            )
            vid_stream = eligible[0] if eligible else None
            aud_stream = yt.streams.filter(only_audio=True).order_by("abr").desc().first()

            dest_path = _unique_dest_path(save_dir, safe_stem, "mp4")

            if vid_stream is not None and aud_stream is not None:
                phase_start, phase_span = 0.0, 68.0
                dl_t0 = time.time()
                vid_path = Path(vid_stream.download(output_path=str(tmp_dir), filename_prefix="vid_"))

                phase_start, phase_span = 68.0, 22.0
                dl_t0 = time.time()
                aud_path = Path(aud_stream.download(output_path=str(tmp_dir), filename_prefix="aud_"))

                job.status = "converting"
                job.progress = 94.0
                job.speed = ""
                job.eta = ""

                # Fast lossless video copy if already MP4/H.264; else fast H.264 transcode
                is_mp4_v = vid_path.suffix.lower() == ".mp4"
                v_codec = ["-c:v", "copy"] if is_mp4_v else ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20"]
                cmd = [
                    "ffmpeg", "-y",
                    "-i", str(vid_path),
                    "-i", str(aud_path),
                    *v_codec,
                    "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart",
                    str(dest_path),
                ]
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode != 0 or not dest_path.exists():
                    # Retry with full re-encode if stream copy had codec mismatch
                    cmd_fb = [
                        "ffmpeg", "-y",
                        "-i", str(vid_path),
                        "-i", str(aud_path),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart",
                        str(dest_path),
                    ]
                    res2 = subprocess.run(cmd_fb, capture_output=True, text=True)
                    if res2.returncode != 0 or not dest_path.exists():
                        raise RuntimeError(f"FFmpeg video merge failed: {(res2.stderr or '')[-300:]}")
            else:
                prog_stream = yt.streams.filter(progressive=True, file_extension="mp4").order_by("resolution").desc().first()
                if prog_stream is None:
                    raise RuntimeError("No downloadable video stream found via PyTube.")
                phase_start, phase_span = 0.0, 95.0
                dl_t0 = time.time()
                raw_mp4 = Path(prog_stream.download(output_path=str(tmp_dir), filename_prefix="prog_"))
                shutil.move(str(raw_mp4), str(dest_path))

            job.output_file = dest_path.name

    job.progress = 100.0
    job.speed = ""
    job.eta = ""
    job.status = "done"


def _download_ytdlp_sync(job: DownloadJob, req: DownloadRequest) -> None:
    save_dir = Path(job.save_dir)
    out_template = str(save_dir / "%(title)s.%(ext)s")
    job.engine_used = "yt-dlp"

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
            if job.title in ("Fetching info…", req.url):
                job.title = p.stem

        mm = merge_re.search(line)
        if mm:
            p = Path(mm.group(1).strip())
            job.output_file = p.name
            job.title = p.stem

    proc.wait()
    if proc.returncode != 0:
        err_tail = next((l for l in reversed(lines) if "ERROR:" in l), lines[-1] if lines else "Download failed")
        raise RuntimeError(err_tail)

    job.progress = 100.0
    job.speed = ""
    job.eta = ""
    job.status = "done"


def _run_download_sync(job: DownloadJob, req: DownloadRequest) -> None:
    is_yt = _is_youtube_url(req.url)
    has_pytube = PyTubeFixYT is not None or PyTubeLegacyYT is not None

    try:
        if req.engine == "pytube":
            _download_pytube_sync(job, req)
            return
        if req.engine == "ytdlp":
            _download_ytdlp_sync(job, req)
            return

        # Auto mode: PyTube FIRST on YouTube URLs (fast, direct Python streams), fallback cleanly to yt-dlp
        if is_yt and has_pytube:
            try:
                _download_pytube_sync(job, req)
                return
            except Exception:
                # Reset progress and seamlessly retry via yt-dlp!
                job.progress = 0.0
                job.speed = ""
                job.eta = ""
                job.error = None
        _download_ytdlp_sync(job, req)
    except Exception as exc:
        job.status = "error"
        job.error = str(exc)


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


@app.get("/", response_class=HTMLResponse)
async def serve_ui() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html", media_type="text/html")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "pytube_available": PyTubeFixYT is not None or PyTubeLegacyYT is not None,
        "music_dir": str(DEFAULT_MUSIC_DIR),
        "downloads_dir": str(DEFAULT_DOWNLOADS_DIR),
    }


@app.post("/api/inspect", response_model=InspectResponse)
async def inspect_url(req: InspectRequest) -> InspectResponse:
    url = req.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Please enter a valid http/https URL.")
    try:
        return await asyncio.to_thread(_inspect_sync, url, req.engine)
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
            engine=req.engine,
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
