import asyncio
from contextlib import asynccontextmanager
import shutil
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

from library import add_folder_config, remove_folder_config, scan_library, validate_library_file
from lyrics import (
    LYRICS_SCHEMA_VERSION,
    clean_track_query,
    fetch_and_sync_lyrics,
    load_cached_lyrics,
    parse_lrc,
    save_cached_lyrics,
)
from models import (
    AddFolderRequest,
    ExportRequest,
    HealthResponse,
    JobCreateResponse,
    JobModel,
    JobResponse,
    LibraryResponse,
    LocalJobRequest,
)
from pipeline import ALLOWED_EXTENSIONS, check_cuda, check_ffmpeg, job_manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    prewarm_task = asyncio.create_task(job_manager.prewarm_existing_jobs())
    try:
        yield
    finally:
        prewarm_task.cancel()


app = FastAPI(title="BandLab Local Stem Separator API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="http://localhost:5173")


@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    cuda_ok, gpu_name = check_cuda()
    return HealthResponse(
        status="ok",
        cuda_available=cuda_ok,
        gpu_name=gpu_name,
        ffmpeg_available=check_ffmpeg(),
    )


@app.post("/api/jobs", response_model=JobCreateResponse, status_code=202)
async def create_job(
    file: UploadFile = File(...),
    model: JobModel = Form("htdemucs_6s"),
) -> JobCreateResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    job, job_dir = job_manager.create_job(filename=file.filename, model=model)
    input_path = job_dir / f"upload{ext}"

    try:
        with open(input_path, "wb") as out_f:
            shutil.copyfileobj(file.file, out_f)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to save upload: {exc}")
    finally:
        await file.close()

    asyncio.create_task(job_manager.process_job(job.job_id, input_path))

    return JobCreateResponse(
        job_id=job.job_id,
        status=job.status,
        filename=job.filename,
        model=job.model,
    )


@app.get("/api/library", response_model=LibraryResponse)
async def get_library() -> LibraryResponse:
    return LibraryResponse(folders=scan_library())


@app.post("/api/library/folders", response_model=LibraryResponse)
async def add_library_folder(req: AddFolderRequest) -> LibraryResponse:
    try:
        add_folder_config(req.path, req.name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return LibraryResponse(folders=scan_library())


@app.delete("/api/library/folders/{folder_id}", response_model=LibraryResponse)
async def delete_library_folder(folder_id: str) -> LibraryResponse:
    remove_folder_config(folder_id)
    return LibraryResponse(folders=scan_library())


@app.post("/api/jobs/from-path", response_model=JobCreateResponse, status_code=202)
async def create_job_from_local_path(req: LocalJobRequest) -> JobCreateResponse:
    try:
        src_path = validate_library_file(req.file_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    job, job_dir = job_manager.create_job(filename=src_path.name, model=req.model)
    input_path = job_dir / f"upload{src_path.suffix.lower()}"
    try:
        shutil.copy2(src_path, input_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to copy local file: {exc}")

    asyncio.create_task(job_manager.process_job(job.job_id, input_path))
    return JobCreateResponse(
        job_id=job.job_id,
        status=job.status,
        filename=job.filename,
        model=job.model,
    )


@app.get("/api/jobs", response_model=list[JobResponse])
async def list_jobs() -> list[JobResponse]:
    return job_manager.list_jobs()


@app.get("/api/jobs/{job_id}", response_model=JobResponse)
async def get_job(job_id: str) -> JobResponse:
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    if job.status not in ("done", "error"):
        job.status = "error"
        job.stage = "Cancelled"
        job.error = "Cancelled by user."
        job_manager._save_job(job)
    return {"status": "cancelled", "job_id": job_id}


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str):
    removed = job_manager.delete_job(job_id)
    if not removed:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"status": "deleted", "job_id": job_id}


@app.get("/api/jobs/{job_id}/stems/{stem_file}")
async def get_stem_file(job_id: str, stem_file: str) -> FileResponse:
    stem_path = job_manager.get_stem_path(job_id, stem_file)
    if not stem_path:
        raise HTTPException(status_code=404, detail="Stem file not found.")
    return FileResponse(
        path=stem_path,
        media_type="audio/wav",
        filename=stem_path.name,
    )


@app.post("/api/jobs/{job_id}/export")
async def export_trim(job_id: str, req: ExportRequest) -> FileResponse:
    try:
        out_path, media_type, dl_name = await asyncio.to_thread(
            job_manager.export_trimmed_mix_sync, job_id, req
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

    return FileResponse(
        path=out_path,
        media_type=media_type,
        filename=dl_name,
    )


class LyricsSaveRequest(BaseModel):
    raw_text: str = ""
    query: str | None = None
    align_to_vocals: bool = True


class LyricsOffsetRequest(BaseModel):
    offset_sec: float = 0.0


class LyricsSyncRequest(BaseModel):
    mode: str = "align"  # "align" | "whisper_only"
    force_transcribe: bool = False


@app.get("/api/jobs/{job_id}/analysis")
async def get_job_analysis(job_id: str, refresh: bool = False):
    job = job_manager.get_job(job_id)
    if not job or job.status != "done":
        raise HTTPException(status_code=404, detail="Completed job not found.")
    return await job_manager.ensure_analysis(job_id, refresh=refresh)


@app.get("/api/jobs/{job_id}/lyrics")
async def get_job_lyrics(job_id: str, q: str | None = None, refresh: bool = False):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return await job_manager.ensure_lyrics(job_id, query=q, refresh=refresh)


@app.post("/api/jobs/{job_id}/lyrics")
async def save_job_lyrics(job_id: str, req: LyricsSaveRequest):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = job_manager._job_dir(job_id)
    dur = float(job.duration or 180.0)
    lines, is_synced = parse_lrc(req.raw_text, dur)
    query = req.query or clean_track_query(job.filename)
    async with job_manager._get_lyrics_lock(job_id):
        if req.align_to_vocals and lines and job_dir.exists():
            data = await asyncio.to_thread(
                fetch_and_sync_lyrics,
                query,
                job_dir,
                dur,
                lines,
                is_synced,
            )
        else:
            data = {
                "version": LYRICS_SCHEMA_VERSION,
                "query": query,
                "source": "custom",
                "vocal_synced": False,
                "offset_sec": 0.0,
                "synced": is_synced,
                "lines": lines,
                "raw": req.raw_text,
            }
        if job_dir.exists():
            save_cached_lyrics(job_dir, data)
    return data


@app.post("/api/jobs/{job_id}/lyrics/sync")
async def resync_job_lyrics(job_id: str, req: LyricsSyncRequest):
    """Force vocal-stem alignment (align existing lyrics to vocals OR transcribe straight from voice)."""
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = job_manager._job_dir(job_id)
    dur = float(job.duration or 180.0)
    async with job_manager._get_lyrics_lock(job_id):
        cached = load_cached_lyrics(job_dir) or {}
        query = (cached.get("query") or clean_track_query(job.filename)).strip()

        if req.mode == "whisper_only":
            data = await asyncio.to_thread(
                fetch_and_sync_lyrics,
                "",
                job_dir,
                dur,
                None,
                False,
                req.force_transcribe,
            )
            data["query"] = query
        else:
            existing_lines = cached.get("lines") if cached.get("source") == "custom" else None
            data = await asyncio.to_thread(
                fetch_and_sync_lyrics,
                query,
                job_dir,
                dur,
                existing_lines,
                bool(cached.get("synced")),
                req.force_transcribe,
            )
        if job_dir.exists():
            save_cached_lyrics(job_dir, data)
    return data


@app.patch("/api/jobs/{job_id}/lyrics/offset")
async def update_lyrics_offset(job_id: str, req: LyricsOffsetRequest):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = job_manager._job_dir(job_id)
    cached = load_cached_lyrics(job_dir)
    if not cached:
        raise HTTPException(status_code=404, detail="Lyrics not loaded yet.")
    cached["offset_sec"] = round(max(-30.0, min(30.0, float(req.offset_sec))), 2)
    save_cached_lyrics(job_dir, cached)
    return cached
