import asyncio
import shutil
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

from analyzer import analyze_job_harmony_sync, load_cached_analysis
from library import add_folder_config, remove_folder_config, scan_library, validate_library_file
from lyrics import clean_track_query, fetch_lrclib_sync, load_cached_lyrics, parse_lrc, save_cached_lyrics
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

app = FastAPI(title="BandLab Local Stem Separator API", version="1.0.0")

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


@app.get("/api/jobs/{job_id}/analysis")
async def get_job_analysis(job_id: str, refresh: bool = False):
    job = job_manager.get_job(job_id)
    if not job or job.status != "done":
        raise HTTPException(status_code=404, detail="Completed job not found.")
    job_dir = job_manager._job_dir(job_id)
    if not refresh:
        cached = load_cached_analysis(job_dir)
        if cached is not None and cached.get("mode") == "cqt_viterbi":
            return cached
    stems_dir = job_dir / "stems"
    return await asyncio.to_thread(analyze_job_harmony_sync, job_dir, stems_dir, float(job.duration or 0.0))


@app.get("/api/jobs/{job_id}/lyrics")
async def get_job_lyrics(job_id: str, q: str | None = None, refresh: bool = False):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = job_manager._job_dir(job_id)
    if not refresh and not q:
        cached = load_cached_lyrics(job_dir)
        # Re-attempt automatically if an older cache only had empty "not_found"
        if cached is not None and (cached.get("lines") or cached.get("source") == "custom"):
            return cached
    search_q = (q or "").strip() or clean_track_query(job.filename)
    data = await asyncio.to_thread(fetch_lrclib_sync, search_q, float(job.duration or 180.0))
    if job_dir.exists():
        save_cached_lyrics(job_dir, data)
    return data


@app.post("/api/jobs/{job_id}/lyrics")
async def save_job_lyrics(job_id: str, req: LyricsSaveRequest):
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    job_dir = job_manager._job_dir(job_id)
    lines, is_synced = parse_lrc(req.raw_text, float(job.duration or 180.0))
    data = {
        "query": req.query or clean_track_query(job.filename),
        "source": "custom",
        "synced": is_synced,
        "lines": lines,
        "raw": req.raw_text,
    }
    if job_dir.exists():
        save_cached_lyrics(job_dir, data)
    return data
