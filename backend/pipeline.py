import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

from models import ExportRequest, JobModel, JobResponse, StemInfo
from analyzer import ANALYSIS_MODE_VERSION, analyze_job_harmony_sync, load_cached_analysis
from lyrics import (
    LYRICS_SCHEMA_VERSION,
    clean_track_query,
    fetch_and_sync_lyrics,
    load_cached_lyrics,
    save_cached_lyrics,
)

BASE_DIR = Path(__file__).resolve().parent
STORAGE_DIR = BASE_DIR / "storage"
MODELS_CACHE_DIR = BASE_DIR / "models_cache"
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
MODELS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".mp4", ".mp3", ".wav", ".m4a", ".mov", ".mkv", ".flac", ".ogg", ".webm"}
STEM_ORDER = [
    "vocals",
    "backing_vocals",
    "vocal_fx",
    "drums",
    "kick",
    "snare",
    "hihat",
    "toms",
    "ride",
    "crash",
    "bass",
    "guitar",
    "piano",
    "wind_brass",
    "other",
]

ROFORMER_6STEM_MODEL = "BS-Roformer-SW.ckpt"
ROFORMER_DEREVERB_MODEL = "dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt"
ROFORMER_KARAOKE_MODEL = "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt"
MDX23C_DRUMSEP_MODEL = "MDX23C-DrumSep-aufr33-jarredou.ckpt"
VR_WIND_MODEL = "17_HP-Wind_Inst-UVR.pth"


def check_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def check_cuda() -> tuple[bool, Optional[str]]:
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            return True, torch.cuda.get_device_name(0)
        return False, None
    except Exception:
        return False, None


def probe_duration(audio_path: Path) -> Optional[float]:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return round(float(res.stdout.strip()), 3)
    except Exception:
        return None


def extract_audio_to_wav(input_path: Path, wav_path: Path) -> Optional[float]:
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "44100",
        "-ac",
        "2",
        str(wav_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"FFmpeg extraction failed: {res.stderr[-500:]}")
    return probe_duration(wav_path)


def run_demucs_sync(
    wav_path: Path,
    out_dir: Path,
    model: JobModel,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> Path:
    cuda_ok, _ = check_cuda()
    device = "cuda" if cuda_ok else "cpu"

    cmd = [
        sys.executable,
        "-m",
        "demucs.separate",
        "-n",
        model,
        "--segment",
        "6",
        "-d",
        device,
        "-o",
        str(out_dir),
        str(wav_path),
    ]

    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        env=env,
    )

    stderr_lines: list[str] = []
    pct_regex = re.compile(r"(\d{1,3})%\|")

    assert proc.stderr is not None
    for line in proc.stderr:
        stderr_lines.append(line)
        match = pct_regex.search(line)
        if match and on_progress:
            raw_pct = min(100, max(0, int(match.group(1))))
            mapped = 15 + int(raw_pct * 0.80)
            on_progress(mapped, f"Separating stems on {device.upper()} ({raw_pct}%)")

    proc.wait()
    if proc.returncode != 0:
        err_tail = "".join(stderr_lines[-20:])
        raise RuntimeError(f"Demucs failed (code {proc.returncode}): {err_tail}")

    stems_dir = out_dir / model / wav_path.stem
    if not stems_dir.exists():
        raise RuntimeError(f"Expected Demucs output directory not found: {stems_dir}")
    return stems_dir


def run_studio_pro_sync(
    wav_path: Path,
    out_dir: Path,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> Path:
    """
    2-Stage Studio Pro 7-Stem Cascade on RTX 4050:
      Stage 1: BS-Roformer-SW.ckpt -> 6 high-accuracy stems (vocals, drums, bass, guitar, piano, other)
      Stage 2: dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt on vocals -> dry vocals + vocal_fx
    """
    import gc
    import torch  # type: ignore
    from audio_separator.separator import Separator  # type: ignore

    if torch.cuda.is_available():
        torch.backends.cudnn.benchmark = True
        torch.set_float32_matmul_precision("high")

    stage1_dir = out_dir / "stage1"
    stage2_dir = out_dir / "stage2"
    final_dir = out_dir / "studio_pro_stems"
    stage1_dir.mkdir(parents=True, exist_ok=True)
    stage2_dir.mkdir(parents=True, exist_ok=True)
    final_dir.mkdir(parents=True, exist_ok=True)

    # Stage 1: BS-RoFormer-SW (6-stem high-precision separation)
    if on_progress:
        on_progress(18, "Stage 1/2: Loading BS-RoFormer 6-Stem on GPU...")

    sep1 = Separator(
        model_file_dir=str(MODELS_CACHE_DIR),
        output_dir=str(stage1_dir),
        output_format="WAV",
        use_autocast=True,
        mdxc_params={"segment_size": 256, "overlap": 2, "batch_size": 4},
    )
    sep1.load_model(model_filename=ROFORMER_6STEM_MODEL)
    if on_progress:
        on_progress(28, "Stage 1/2: Separating 6 instruments with BS-RoFormer...")
    stage1_files = sep1.separate(str(wav_path))

    # Free GPU VRAM completely before Stage 2
    del sep1
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    def _resolve_path(f: str, base: Path) -> Path:
        p = Path(f)
        return p if p.is_absolute() else base / p

    stem_map: dict[str, Path] = {}
    for raw_f in stage1_files:
        p = _resolve_path(raw_f, stage1_dir)
        lower = p.stem.lower()
        for candidate in ("vocals", "drums", "bass", "guitar", "piano", "other"):
            if f"({candidate})" in lower or lower.endswith(f"_{candidate}") or lower == candidate:
                stem_map[candidate] = p
                break

    if "vocals" not in stem_map:
        raise RuntimeError(f"BS-RoFormer did not produce expected vocals stem. Files: {stage1_files}")

    # Move instrumental stems directly to final_dir
    for name in ("drums", "bass", "guitar", "piano", "other"):
        if name in stem_map:
            shutil.move(str(stem_map[name]), str(final_dir / f"{name}.wav"))

    # Stage 2: Mel-Band RoFormer De-Reverb on vocals -> Dry Vocals + Vocal FX
    if on_progress:
        on_progress(68, "Stage 2/2: Separating Dry Vocals vs Vocal Reverb/FX...")

    sep2 = Separator(
        model_file_dir=str(MODELS_CACHE_DIR),
        output_dir=str(stage2_dir),
        output_format="WAV",
        use_autocast=True,
        mdxc_params={"segment_size": 256, "overlap": 2, "batch_size": 4},
    )
    sep2.load_model(model_filename=ROFORMER_DEREVERB_MODEL)
    stage2_files = sep2.separate(str(stem_map["vocals"]))

    del sep2
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    dry_path: Optional[Path] = None
    fx_path: Optional[Path] = None
    for raw_f in stage2_files:
        p = _resolve_path(raw_f, stage2_dir)
        lower = p.stem.lower()
        if "noreverb" in lower or "dry" in lower or "no_reverb" in lower:
            dry_path = p
        elif "reverb" in lower or "wet" in lower:
            fx_path = p

    if dry_path and dry_path.exists():
        shutil.move(str(dry_path), str(final_dir / "vocals.wav"))
    else:
        shutil.move(str(stem_map["vocals"]), str(final_dir / "vocals.wav"))

    if fx_path and fx_path.exists():
        shutil.move(str(fx_path), str(final_dir / "vocal_fx.wav"))

    if on_progress:
        on_progress(95, "Finalizing 7 Studio Pro stems...")
    return final_dir


def run_studio_ultra_sync(
    wav_path: Path,
    out_dir: Path,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> Path:
    """
    5-Stage Ultra Deep Breakdown on RTX 4050 (FP16 Autocast + VRAM cleanup between stages):
      1. BS-Roformer-SW -> vocals, drums, bass, guitar, piano, other
      2. Mel-Band De-Reverb on vocals -> dry vocals + vocal_fx
      3. Mel-Band Karaoke on dry vocals -> lead vocals + backing_vocals
      4. MDX23C DrumSep on drums -> kick, snare, hihat, toms, ride, crash
      5. VR Wind Inst on other -> wind_brass + other (synths/pads)
    """
    import gc
    import torch  # type: ignore
    from audio_separator.separator import Separator  # type: ignore

    if torch.cuda.is_available():
        torch.backends.cudnn.benchmark = True
        torch.set_float32_matmul_precision("high")

    final_dir = out_dir / "studio_ultra_stems"
    final_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(f: str, base: Path) -> Path:
        p = Path(f)
        return p if p.is_absolute() else base / p

    def _run_model(model_filename: str, input_audio: Path, stage_name: str) -> tuple[list[Path], Path]:
        sdir = out_dir / stage_name
        sdir.mkdir(parents=True, exist_ok=True)
        sep = Separator(
            model_file_dir=str(MODELS_CACHE_DIR),
            output_dir=str(sdir),
            output_format="WAV",
            use_autocast=True,
            mdxc_params={"segment_size": 256, "overlap": 2, "batch_size": 4},
        )
        sep.load_model(model_filename=model_filename)
        raw_files = sep.separate(str(input_audio))
        del sep
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return [_resolve(f, sdir) for f in raw_files], sdir

    # Stage 1: 6 Core Instruments
    if on_progress:
        on_progress(15, "Stage 1/5: BS-RoFormer 6-Stem core split...")
    s1_files, _ = _run_model(ROFORMER_6STEM_MODEL, wav_path, "ultra_s1")
    core: dict[str, Path] = {}
    for p in s1_files:
        lower = p.stem.lower()
        for c in ("vocals", "drums", "bass", "guitar", "piano", "other"):
            if f"({c})" in lower or lower.endswith(f"_{c}") or lower == c:
                core[c] = p
                break

    for keep in ("bass", "guitar", "piano"):
        if keep in core and core[keep].exists():
            shutil.move(str(core[keep]), str(final_dir / f"{keep}.wav"))

    # Stage 2: Dry Vocals vs Vocal FX
    dry_vocals_src: Optional[Path] = core.get("vocals")
    if dry_vocals_src and dry_vocals_src.exists():
        if on_progress:
            on_progress(35, "Stage 2/5: Separating Dry Vocals vs Vocal FX...")
        s2_files, _ = _run_model(ROFORMER_DEREVERB_MODEL, dry_vocals_src, "ultra_s2")
        for p in s2_files:
            lower = p.stem.lower()
            if "noreverb" in lower or "dry" in lower or "no_reverb" in lower:
                dry_vocals_src = p
            elif "reverb" in lower or "wet" in lower:
                shutil.move(str(p), str(final_dir / "vocal_fx.wav"))

    # Stage 3: Lead Vocals vs Backing Vocals
    if dry_vocals_src and dry_vocals_src.exists():
        if on_progress:
            on_progress(52, "Stage 3/5: Separating Lead vs Backing Vocals...")
        s3_files, _ = _run_model(ROFORMER_KARAOKE_MODEL, dry_vocals_src, "ultra_s3")
        lead_found = False
        for p in s3_files:
            lower = p.stem.lower()
            if "(instrumental)" in lower or "backing" in lower:
                shutil.move(str(p), str(final_dir / "backing_vocals.wav"))
            elif "(vocals)" in lower or "lead" in lower:
                shutil.move(str(p), str(final_dir / "vocals.wav"))
                lead_found = True
        if not lead_found and dry_vocals_src.exists():
            shutil.move(str(dry_vocals_src), str(final_dir / "vocals.wav"))

    # Stage 4: Drum Sub-Split (Kick, Snare, Hi-Hat, Toms, Ride, Crash)
    drums_src = core.get("drums")
    if drums_src and drums_src.exists():
        if on_progress:
            on_progress(68, "Stage 4/5: Splitting Drums (Kick, Snare, Hi-Hat, Toms, Cymbals)...")
        s4_files, _ = _run_model(MDX23C_DRUMSEP_MODEL, drums_src, "ultra_s4")
        drum_map_rules = [
            ("kick", ("(kick)", "_kick")),
            ("snare", ("(snare)", "_snare")),
            ("hihat", ("(hh)", "(hihat)", "_hh", "_hihat")),
            ("toms", ("(toms)", "(tom)", "_toms", "_tom")),
            ("ride", ("(ride)", "_ride")),
            ("crash", ("(crash)", "_crash")),
        ]
        produced_sub = 0
        for p in s4_files:
            lower = p.stem.lower()
            for target_name, tokens in drum_map_rules:
                if any(tok in lower for tok in tokens):
                    shutil.move(str(p), str(final_dir / f"{target_name}.wav"))
                    produced_sub += 1
                    break
        if produced_sub == 0 and drums_src.exists():
            shutil.move(str(drums_src), str(final_dir / "drums.wav"))

    # Stage 5: Wind/Brass vs Synths/Pads from Other
    other_src = core.get("other")
    if other_src and other_src.exists():
        if on_progress:
            on_progress(84, "Stage 5/5: Splitting Wind/Brass vs Synths/Pads from Other...")
        s5_files, _ = _run_model(VR_WIND_MODEL, other_src, "ultra_s5")
        other_saved = False
        for p in s5_files:
            lower = p.stem.lower()
            if "(no woodwinds)" in lower or "no wind" in lower:
                shutil.move(str(p), str(final_dir / "other.wav"))
                other_saved = True
            elif "(woodwinds)" in lower or "(wind)" in lower:
                shutil.move(str(p), str(final_dir / "wind_brass.wav"))
        if not other_saved and other_src.exists():
            shutil.move(str(other_src), str(final_dir / "other.wav"))

    if on_progress:
        on_progress(96, "Finalizing Ultra Deep stems...")
    return final_dir


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, JobResponse] = {}
        self._gpu_lock = asyncio.Lock()
        self._analysis_locks: dict[str, asyncio.Lock] = {}
        self._lyrics_locks: dict[str, asyncio.Lock] = {}
        self._load_existing_jobs()

    def _get_analysis_lock(self, job_id: str) -> asyncio.Lock:
        lock = self._analysis_locks.get(job_id)
        if lock is None:
            lock = asyncio.Lock()
            self._analysis_locks[job_id] = lock
        return lock

    def _get_lyrics_lock(self, job_id: str) -> asyncio.Lock:
        lock = self._lyrics_locks.get(job_id)
        if lock is None:
            lock = asyncio.Lock()
            self._lyrics_locks[job_id] = lock
        return lock

    async def ensure_analysis(self, job_id: str, refresh: bool = False) -> dict:
        """Compute or return cached CQT+Viterbi harmony analysis (deduplicated per job)."""
        job = self.get_job(job_id)
        if not job:
            raise ValueError("Job not found.")
        job_dir = self._job_dir(job_id)
        stems_dir = job_dir / "stems"
        async with self._get_analysis_lock(job_id):
            if not refresh:
                cached = load_cached_analysis(job_dir)
                if cached is not None and cached.get("mode") == ANALYSIS_MODE_VERSION:
                    return cached
            return await asyncio.to_thread(
                analyze_job_harmony_sync, job_dir, stems_dir, float(job.duration or 0.0)
            )

    async def ensure_lyrics(
        self,
        job_id: str,
        query: Optional[str] = None,
        refresh: bool = False,
    ) -> dict:
        """Compute or return cached v3 RTX-neural vocal-synced lyrics (deduplicated per job)."""
        job = self.get_job(job_id)
        if not job:
            raise ValueError("Job not found.")
        job_dir = self._job_dir(job_id)
        async with self._get_lyrics_lock(job_id):
            if not refresh and not query:
                cached = load_cached_lyrics(job_dir)
                if (
                    cached is not None
                    and cached.get("version") == LYRICS_SCHEMA_VERSION
                    and (cached.get("lines") or cached.get("source") == "custom")
                ):
                    return cached
            search_q = (query or "").strip() or clean_track_query(job.filename)
            data = await asyncio.to_thread(
                fetch_and_sync_lyrics,
                search_q,
                job_dir,
                float(job.duration or 180.0),
            )
            if job_dir.exists():
                save_cached_lyrics(job_dir, data)
            return data

    async def prewarm_existing_jobs(self) -> None:
        """Quietly pre-process missing v3 lyrics & CQT chords for already-completed songs in background."""
        await asyncio.sleep(2.0)
        for job in self.list_jobs():
            if job.status != "done":
                continue
            job_dir = self._job_dir(job.job_id)
            if not (job_dir / "stems").exists():
                continue
            # Yield immediately whenever a user stem-separation job holds the GPU
            while self._gpu_lock.locked():
                await asyncio.sleep(2.0)
            try:
                cached_an = load_cached_analysis(job_dir)
                if cached_an is None or cached_an.get("mode") != ANALYSIS_MODE_VERSION:
                    await self.ensure_analysis(job.job_id)
            except Exception:
                pass
            while self._gpu_lock.locked():
                await asyncio.sleep(2.0)
            try:
                cached_ly = load_cached_lyrics(job_dir)
                if cached_ly is None or cached_ly.get("version") != LYRICS_SCHEMA_VERSION:
                    async with self._gpu_lock:
                        await self.ensure_lyrics(job.job_id)
            except Exception:
                pass
            await asyncio.sleep(0.5)

    def _job_dir(self, job_id: str) -> Path:
        return STORAGE_DIR / job_id

    def _job_meta_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "job.json"

    def _save_job(self, job: JobResponse) -> None:
        meta_path = self._job_meta_path(job.job_id)
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(job.model_dump_json(indent=2), encoding="utf-8")

    def _load_existing_jobs(self) -> None:
        if not STORAGE_DIR.exists():
            return
        for child in STORAGE_DIR.iterdir():
            if not child.is_dir():
                continue
            meta = child / "job.json"
            if meta.exists():
                try:
                    job = JobResponse.model_validate_json(meta.read_text(encoding="utf-8"))
                    if job.status in ("queued", "extracting", "separating"):
                        job.status = "error"
                        job.stage = "Interrupted"
                        job.error = "Server restarted before job completed."
                        self._save_job(job)
                    self._jobs[job.job_id] = job
                except Exception:
                    continue

    def create_job(self, filename: str, model: JobModel) -> tuple[JobResponse, Path]:
        job_id = uuid.uuid4().hex[:10]
        job_dir = self._job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)

        job = JobResponse(
            job_id=job_id,
            status="queued",
            progress=0,
            stage="Queued for processing",
            filename=filename,
            model=model,
            created_at=time.time(),
        )
        self._jobs[job_id] = job
        self._save_job(job)
        return job, job_dir

    def get_job(self, job_id: str) -> Optional[JobResponse]:
        return self._jobs.get(job_id)

    def list_jobs(self) -> list[JobResponse]:
        return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def delete_job(self, job_id: str) -> bool:
        existed = job_id in self._jobs
        self._jobs.pop(job_id, None)
        job_dir = self._job_dir(job_id)
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
            existed = True
        return existed

    def get_stem_path(self, job_id: str, stem_file: str) -> Optional[Path]:
        safe_name = Path(stem_file).name
        stem_path = self._job_dir(job_id) / "stems" / safe_name
        if stem_path.exists() and stem_path.is_file():
            return stem_path
        return None

    async def process_job(self, job_id: str, input_path: Path) -> None:
        job = self._jobs[job_id]
        job_dir = self._job_dir(job_id)
        wav_path = job_dir / "source.wav"
        demucs_out = job_dir / "demucs_out"
        final_stems_dir = job_dir / "stems"
        final_stems_dir.mkdir(exist_ok=True)

        def update(
            status: Optional[str] = None,
            progress: Optional[int] = None,
            stage: Optional[str] = None,
        ) -> None:
            if status is not None:
                job.status = status  # type: ignore
            if progress is not None:
                job.progress = progress
            if stage is not None:
                job.stage = stage
            self._save_job(job)

        try:
            update(status="extracting", progress=5, stage="Extracting audio with FFmpeg")
            duration = await asyncio.to_thread(extract_audio_to_wav, input_path, wav_path)
            job.duration = duration
            update(status="separating", progress=15, stage="Waiting for GPU")

            async with self._gpu_lock:
                if job.model == "studio_ultra":
                    update(status="separating", progress=15, stage="Starting Ultra Deep 5-Stage GPU pipeline")
                    stems_src_dir = await asyncio.to_thread(
                        run_studio_ultra_sync,
                        wav_path,
                        demucs_out,
                        lambda pct, stg: update(progress=pct, stage=stg),
                    )
                elif job.model == "studio_pro":
                    update(status="separating", progress=15, stage="Starting Studio Pro 7-Stem GPU pipeline")
                    stems_src_dir = await asyncio.to_thread(
                        run_studio_pro_sync,
                        wav_path,
                        demucs_out,
                        lambda pct, stg: update(progress=pct, stage=stg),
                    )
                else:
                    update(status="separating", progress=15, stage=f"Loading {job.model} on GPU")
                    stems_src_dir = await asyncio.to_thread(
                        run_demucs_sync,
                        wav_path,
                        demucs_out,
                        job.model,
                        lambda pct, stg: update(progress=pct, stage=stg),
                    )

            update(progress=96, stage="Finalizing stems")
            stem_infos: list[StemInfo] = []
            wav_files = {f.stem: f for f in stems_src_dir.glob("*.wav")}

            ordered_names = [s for s in STEM_ORDER if s in wav_files] + [
                s for s in sorted(wav_files.keys()) if s not in STEM_ORDER
            ]
            for stem_name in ordered_names:
                src_file = wav_files[stem_name]
                dst_file = final_stems_dir / f"{stem_name}.wav"
                shutil.move(str(src_file), str(dst_file))
                stem_infos.append(
                    StemInfo(
                        name=stem_name,
                        url=f"/api/jobs/{job_id}/stems/{stem_name}.wav",
                    )
                )

            # Cleanup heavy intermediate demucs folder & source wav to save disk space
            shutil.rmtree(demucs_out, ignore_errors=True)
            if wav_path.exists():
                wav_path.unlink(missing_ok=True)

            job.stems = stem_infos
            self._save_job(job)

            # Auto pre-process Key/Chords (CQT+Viterbi) & Vocal-Synced Lyrics (RTX Neural 20ms)
            # in parallel right before marking Completed so switching to Lyrics/Chords is instant!
            update(progress=97, stage="Analyzing Key, Chords & Syncing Lyrics to Vocals (AI)...")

            async def _safe_analysis() -> None:
                try:
                    await self.ensure_analysis(job_id)
                except Exception:
                    pass

            async def _safe_lyrics() -> None:
                try:
                    async with self._gpu_lock:
                        await self.ensure_lyrics(job_id)
                except Exception:
                    pass

            await asyncio.gather(_safe_analysis(), _safe_lyrics())
            update(status="done", progress=100, stage="Completed")
        except Exception as exc:
            job.error = str(exc)
            update(status="error", stage="Failed")

    def export_trimmed_mix_sync(self, job_id: str, req: ExportRequest) -> tuple[Path, str, str]:
        job = self.get_job(job_id)
        if not job or job.status != "done":
            raise ValueError("Job not found or not yet completed.")
        if req.end_sec <= req.start_sec:
            raise ValueError("end_sec must be greater than start_sec.")

        active_stems = [s for s in req.stems if s.volume > 0.0]
        if not active_stems:
            raise ValueError("At least one stem must have volume > 0.")

        input_args: list[str] = []
        filter_parts: list[str] = []
        mix_labels: list[str] = []

        drum_stems = {"drums", "kick", "snare", "hihat", "toms", "ride", "crash"}
        pitch_ratio = 2.0 ** (req.transpose_semitones / 12.0)

        for idx, stem_cfg in enumerate(active_stems):
            stem_path = self.get_stem_path(job_id, f"{stem_cfg.name}.wav")
            if not stem_path:
                raise ValueError(f"Stem '{stem_cfg.name}' not found for job {job_id}.")
            input_args.extend(
                ["-ss", f"{req.start_sec:.3f}", "-to", f"{req.end_sec:.3f}", "-i", str(stem_path)]
            )
            label = f"a{idx}"
            should_shift = req.transpose_semitones != 0 and not (
                req.keep_drums_natural and stem_cfg.name in drum_stems
            )
            if should_shift:
                filter_parts.append(
                    f"[{idx}:a]volume={stem_cfg.volume:.3f},rubberband=pitch={pitch_ratio:.6f}:tempo=1.0[{label}]"
                )
            else:
                filter_parts.append(f"[{idx}:a]volume={stem_cfg.volume:.3f}[{label}]")
            mix_labels.append(f"[{label}]")

        if len(mix_labels) == 1:
            filter_complex = filter_parts[0]
            map_label = mix_labels[0]
        else:
            amix = f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0[out]"
            filter_complex = ";".join(filter_parts + [amix])
            map_label = "[out]"

        exports_dir = self._job_dir(job_id) / "exports"
        exports_dir.mkdir(exist_ok=True)

        stem_base = Path(job.filename).stem
        safe_base = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem_base).strip("_") or "practice"
        export_id = uuid.uuid4().hex[:6]

        if req.format == "wav":
            out_path = exports_dir / f"{safe_base}_trim_{export_id}.wav"
            codec_args = ["-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2"]
            media_type = "audio/wav"
            dl_name = f"{safe_base}_trim.wav"
        else:
            out_path = exports_dir / f"{safe_base}_trim_{export_id}.mp3"
            codec_args = ["-c:a", "libmp3lame", "-b:a", "320k"]
            media_type = "audio/mpeg"
            dl_name = f"{safe_base}_trim.mp3"

        cmd = [
            "ffmpeg",
            "-y",
            *input_args,
            "-filter_complex",
            filter_complex,
            "-map",
            map_label,
            *codec_args,
            str(out_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"FFmpeg export failed: {res.stderr[-500:]}")

        return out_path, media_type, dl_name


job_manager = JobManager()
