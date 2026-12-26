# BandLab Local — Shared Agent Contract (`AGENTS.md`)

> Read this file first before modifying any code. Both **Antigravity** (Backend / AI Pipeline / Integration) and **ChatGPT Codex** (Frontend / Web Audio Engine / UI) work in parallel against this exact contract.

## 1. Project Goal
A local-first **Stem Separator & Practice Trimmer** web app for musicians.
- User drops an `.mp4` (or `.mp3`, `.wav`, `.m4a`, `.mov`) music file.
- Backend extracts audio with FFmpeg and separates stems locally on NVIDIA RTX 4050 (6 GB VRAM) using Meta Demucs v4 (`htdemucs_6s` 6-stem or `htdemucs` 4-stem).
- Frontend loads all stems into a **sample-accurate Web Audio API multitrack engine** so musicians can instantly Mute/Solo/Filter instruments (Vocals, Drums, Bass, Guitar, Piano, Other), set an A–B loop/trim region on the waveform, and export the trimmed/filtered practice mix.

## 2. Folder Ownership (Avoid Merge Conflicts)
- `backend/` — Owned by **Antigravity** (FastAPI, FFmpeg, PyTorch CUDA, Demucs)
- `frontend/` — Owned by **ChatGPT Codex** (Vite, React, TypeScript, Tailwind CSS, Web Audio API)
- `AGENTS.md` — Shared contract (do not break API schemas without updating both sides)

## 3. Environment Facts (Windows)
- GPU: NVIDIA GeForce RTX 4050 Laptop GPU (6 GB VRAM) -> Demucs MUST use `--segment 6` and a single-worker GPU lock to avoid CUDA OOM.
- FFmpeg: `ffmpeg` is available on system `PATH`.
- Backend URL: `http://localhost:8000`
- Frontend URL: `http://localhost:5173` (CORS enabled on backend for `localhost:5173` and `127.0.0.1:5173`)

## 4. Strict REST API Contract

### `GET /api/health`
Returns backend readiness & CUDA availability.
```json
{
  "status": "ok",
  "cuda_available": true,
  "gpu_name": "NVIDIA GeForce RTX 4050 Laptop GPU",
  "ffmpeg_available": true
}
```

### `POST /api/jobs`
Creates a stem separation job.
- Content-Type: `multipart/form-data`
- Fields:
  - `file`: UploadFile (`.mp4`, `.mp3`, `.wav`, `.m4a`, `.mov`, `.flac`, `.ogg`)
  - `model`: string (optional, default `"htdemucs_6s"`, allowed: `"htdemucs_6s"` | `"htdemucs"`)
- Response (`202 Accepted` or `200 OK`):
```json
{
  "job_id": "a1b2c3d4",
  "status": "queued",
  "filename": "song.mp4",
  "model": "htdemucs_6s"
}
```

### `GET /api/jobs/{job_id}`
Polls job progress and returns stem URLs when done.
- Status values: `"queued"` | `"extracting"` | `"separating"` | `"done"` | `"error"`
- Response (`200 OK`):
```json
{
  "job_id": "a1b2c3d4",
  "status": "done",
  "progress": 100,
  "stage": "Completed",
  "filename": "song.mp4",
  "model": "htdemucs_6s",
  "duration": 214.52,
  "stems": [
    { "name": "vocals", "url": "/api/jobs/a1b2c3d4/stems/vocals.wav" },
    { "name": "drums",  "url": "/api/jobs/a1b2c3d4/stems/drums.wav" },
    { "name": "bass",   "url": "/api/jobs/a1b2c3d4/stems/bass.wav" },
    { "name": "guitar", "url": "/api/jobs/a1b2c3d4/stems/guitar.wav" },
    { "name": "piano",  "url": "/api/jobs/a1b2c3d4/stems/piano.wav" },
    { "name": "other",  "url": "/api/jobs/a1b2c3d4/stems/other.wav" }
  ],
  "error": null
}
```
*(When `model` is `"htdemucs"`, `stems` contains 4 items: `vocals`, `drums`, `bass`, `other`.)*

### `GET /api/jobs`
Lists recent completed/active jobs so the user can reload previous songs without re-processing.
- Response (`200 OK`): Array of Job objects (same shape as `GET /api/jobs/{job_id}`).

### `GET /api/jobs/{job_id}/stems/{stem_file}`
Streams the stem audio file (`.wav`) with HTTP Range support and CORS headers.

### `POST /api/jobs/{job_id}/export`
Trims and mixes selected stems using FFmpeg and returns a downloadable audio file.
- Content-Type: `application/json`
- Body:
```json
{
  "start_sec": 30.0,
  "end_sec": 65.5,
  "format": "mp3",
  "stems": [
    { "name": "drums", "volume": 1.0 },
    { "name": "bass", "volume": 1.0 },
    { "name": "guitar", "volume": 0.8 }
  ]
}
```
- `format`: `"mp3"` | `"wav"` (default `"mp3"`)
- `stems`: non-empty list of active stems with volume `0.0` to `2.0`.
- Response: Binary audio file (`audio/mpeg` or `audio/wav`) with `Content-Disposition: attachment; filename="..._trim.mp3"`.

## 5. Audio Engineering Rules for AI Agents
1. **Frontend Sync:** NEVER use multiple `<audio>` HTML tags for stems — they drift. Always decode all stems into `AudioBuffer`s and schedule `AudioBufferSourceNode`s against one `AudioContext.currentTime`.
2. **Click-Free Mute/Solo:** Always use `gainNode.gain.setTargetAtTime(target, ctx.currentTime, 0.015)` instead of directly assigning `.value`.
3. **Solo Logic:** If ANY stem has `solo === true`, only soloed stems play (at their volume); all non-soloed stems gain `0`. Otherwise, muted stems gain `0` and unmuted stems play at their volume.
4. **Backend GPU Safety:** Never run two Demucs jobs concurrently on 6 GB VRAM. Always guard Demucs with an `asyncio.Lock` and pass `--segment 6`.
