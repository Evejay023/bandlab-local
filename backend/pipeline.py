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
from vocal_aligner import transcribe_vocal_chunks_groq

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

# RTX 4050 (6 GB VRAM) Tensor-Core sweet spot with FP16 autocast (~2.8-3.4 GB peak VRAM, ~1.6x faster than batch_size=4)
GPU_MDXC_BATCH_SIZE = 8
MAX_WAVE_SIZE = 6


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


def _create_separator(model_filename: str, output_dir: Path, batch_size: int = GPU_MDXC_BATCH_SIZE):
    from audio_separator.separator import Separator  # type: ignore

    sep = Separator(
        model_file_dir=str(MODELS_CACHE_DIR),
        output_dir=str(output_dir),
        output_format="WAV",
        use_autocast=True,
        mdxc_params={"segment_size": 256, "overlap": 2, "batch_size": batch_size},
    )
    sep.load_model(model_filename=model_filename)
    return sep


def _separate_with_oom_guard(sep_holder: list, model_filename: str, output_dir: Path, input_audio: Path) -> list[Path]:
    """Run sep.separate() on the already-loaded GPU model; auto-fallback to batch_size=4 if VRAM spikes."""
    import gc
    import torch  # type: ignore

    def _resolve(f: str) -> Path:
        p = Path(f)
        return p if p.is_absolute() else output_dir / p

    try:
        raw_files = sep_holder[0].separate(str(input_audio))
        return [_resolve(f) for f in raw_files]
    except RuntimeError as exc:
        if "out of memory" not in str(exc).lower():
            raise
        del sep_holder[0]
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        sep_holder[0] = _create_separator(model_filename, output_dir, batch_size=4)
        raw_files = sep_holder[0].separate(str(input_audio))
        return [_resolve(f) for f in raw_files]


def _run_dual_gpu_stages(
    stage_a: Callable[[], None],
    stage_b: Callable[[], None],
) -> None:
    """
    Run two independent low-VRAM GPU stages CONCURRENTLY on RTX 4050 (e.g. De-Reverb + VR Wind = ~1.8 GB,
    or Karaoke + MDX23C DrumSep = ~2.3 GB out of 6.0 GB VRAM!).
    Falls back cleanly to sequential execution if CUDA ever signals OOM.
    """
    import concurrent.futures
    import gc
    import torch  # type: ignore

    if not torch.cuda.is_available():
        stage_a()
        stage_b()
        return

    err_a: list[BaseException] = []
    err_b: list[BaseException] = []

    def _wrap(fn: Callable[[], None], bucket: list[BaseException]) -> None:
        try:
            fn()
        except BaseException as exc:
            bucket.append(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        fa = ex.submit(_wrap, stage_a, err_a)
        fb = ex.submit(_wrap, stage_b, err_b)
        fa.result()
        fb.result()

    # If either thread hit transient CUDA OOM while sharing VRAM, clean cache & retry sequentially
    if err_a or err_b:
        oom_a = any("out of memory" in str(e).lower() for e in err_a)
        oom_b = any("out of memory" in str(e).lower() for e in err_b)
        if oom_a or oom_b:
            gc.collect()
            torch.cuda.empty_cache()
            if oom_a:
                stage_a()
            if oom_b:
                stage_b()
            return
        if err_a:
            raise err_a[0]
        if err_b:
            raise err_b[0]


def run_studio_wave_sync(
    model: JobModel,
    wave_entries: list[dict],
) -> None:
    """
    Heterogeneous Multi-Song RTX 4050 DAG Pipeline!
    1. Stage 1 (BS-RoFormer 6-Stem, batch_size=8, loaded ONCE for whole wave):
       The INSTANT each song finishes Stage 1, triggers `on_stage1_ready(early_stems_dir)`
       so CPU NNLS Chords + Cloud Whisper Lyrics start IMMEDIATELY IN PARALLEL while the GPU
       continues Stages 2-5! (Zero waiting at the end!)
    2. Dual-Branch Concurrent GPU Execution (for Ultra 14):
       - Wave A+B in parallel: Stage 2 (De-Reverb ~1.4GB) || Stage 5 (VR Wind ~0.4GB)
       - Wave C+D in parallel: Stage 3 (Karaoke ~1.4GB) || Stage 4 (MDX23C 6-Piece DrumSep ~0.9GB)
    3. Finalize: Chords & Whisper are ALREADY finished -> instant 20ms MMS_FA polish -> Plug & Play!
    """
    import gc
    import torch  # type: ignore

    if torch.cuda.is_available():
        torch.backends.cudnn.benchmark = True
        torch.set_float32_matmul_precision("high")

    is_ultra = model == "studio_ultra"
    wave_count = len(wave_entries)
    wave_tag = f" [RTX Wave · {wave_count} songs]" if wave_count > 1 else ""

    state: dict[str, dict] = {}
    for entry in wave_entries:
        jid = entry["job_id"]
        final_dir = entry["out_dir"] / ("studio_ultra_stems" if is_ultra else "studio_pro_stems")
        final_dir.mkdir(parents=True, exist_ok=True)
        uniq_src = entry["out_dir"] / f"{jid}_src.wav"
        if not uniq_src.exists():
            try:
                os.link(str(entry["wav_path"]), str(uniq_src))
            except OSError:
                shutil.copy2(str(entry["wav_path"]), str(uniq_src))
        state[jid] = {
            "entry": entry,
            "final_dir": final_dir,
            "src": uniq_src,
            "core": {},
            "dry_vocals": None,
            "failed": False,
        }

    def _active_items() -> list[dict]:
        return [
            st for st in state.values()
            if not st["failed"] and not st["entry"]["is_cancelled"]()
        ]

    def _link_or_copy(src: Path, dst: Path) -> None:
        if dst.exists():
            return
        try:
            os.link(str(src), str(dst))
        except OSError:
            shutil.copy2(str(src), str(dst))

    def _run_wave_stage(
        model_filename: str,
        stage_slug: str,
        pct_start: int,
        pct_end: int,
        stage_label: str,
        get_input: Callable[[dict], Optional[Path]],
        handle_outputs: Callable[[dict, list[Path]], None],
        batch_size: int = GPU_MDXC_BATCH_SIZE,
    ) -> None:
        actives = [st for st in _active_items() if get_input(st) is not None]
        if not actives:
            return
        stage_dir = actives[0]["entry"]["out_dir"] / f"wave_{stage_slug}"
        stage_dir.mkdir(parents=True, exist_ok=True)

        for st in actives:
            st["entry"]["on_progress"](pct_start, f"{stage_label} — Loading on RTX GPU{wave_tag}")

        sep_holder = [_create_separator(model_filename, stage_dir, batch_size=batch_size)]
        try:
            total = len(actives)
            for idx, st in enumerate(actives):
                if st["entry"]["is_cancelled"]():
                    continue
                inp = get_input(st)
                if inp is None or not inp.exists():
                    continue
                sub_tag = f" ({idx + 1}/{total})" if total > 1 else ""
                st["entry"]["on_progress"](
                    pct_start + int((pct_end - pct_start) * 0.25),
                    f"{stage_label}{sub_tag}...",
                )
                try:
                    out_files = _separate_with_oom_guard(sep_holder, model_filename, stage_dir, inp)
                    handle_outputs(st, out_files)
                    st["entry"]["on_progress"](pct_end, f"{stage_label} done{wave_tag}")
                except Exception as exc:
                    st["failed"] = True
                    st["entry"]["on_error"](exc)
        finally:
            if sep_holder:
                del sep_holder[0]
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    # STAGE 1: BS-RoFormer 6-Stem Core Split (Loaded ONCE for entire wave!)
    # Immediately snapshots 6 core stems via zero-copy hardlink and launches CPU Chords + Cloud Lyrics in parallel!
    def _s1_out(st: dict, files: list[Path]) -> None:
        core: dict[str, Path] = {}
        for p in files:
            lower = p.stem.lower()
            for c in ("vocals", "drums", "bass", "guitar", "piano", "other"):
                if f"({c})" in lower or lower.endswith(f"_{c}") or lower == c:
                    core[c] = p
                    break
        if "vocals" not in core:
            raise RuntimeError(f"BS-RoFormer did not produce vocals stem. Files: {[f.name for f in files]}")
        st["core"] = core

        # Zero-copy hardlink snapshot of all 6 Stage-1 stems for parallel CPU Chords & Cloud Whisper!
        early_dir = st["entry"]["out_dir"] / "early_stems"
        early_dir.mkdir(parents=True, exist_ok=True)
        for cname, cpath in core.items():
            if cpath.exists():
                _link_or_copy(cpath, early_dir / f"{cname}.wav")

        keep_direct = ("bass", "guitar", "piano") if is_ultra else ("drums", "bass", "guitar", "piano", "other")
        for keep in keep_direct:
            if keep in core and core[keep].exists():
                shutil.move(str(core[keep]), str(st["final_dir"] / f"{keep}.wav"))
        voc_uniq = st["entry"]["out_dir"] / f"{st['entry']['job_id']}_voc.wav"
        shutil.move(str(core["vocals"]), str(voc_uniq))
        st["dry_vocals"] = voc_uniq
        if is_ultra:
            if "drums" in core and core["drums"].exists():
                d_u = st["entry"]["out_dir"] / f"{st['entry']['job_id']}_drums.wav"
                shutil.move(str(core["drums"]), str(d_u))
                st["drums_src"] = d_u
            if "other" in core and core["other"].exists():
                o_u = st["entry"]["out_dir"] / f"{st['entry']['job_id']}_other.wav"
                shutil.move(str(core["other"]), str(o_u))
                st["other_src"] = o_u

        # Fire parallel CPU Chords + Cloud Whisper Lyrics RIGHT NOW while GPU moves to Stage 2!
        on_s1_cb = st["entry"].get("on_stage1_ready")
        if callable(on_s1_cb):
            on_s1_cb(early_dir)

    _run_wave_stage(
        ROFORMER_6STEM_MODEL,
        "s1_roformer6",
        16,
        36 if is_ultra else 65,
        "Stage 1/5: BS-RoFormer 6-Stem" if is_ultra else "Stage 1/2: BS-RoFormer 6-Stem",
        lambda st: st["src"],
        _s1_out,
    )

    # STAGE 2: Mel-Band De-Reverb (Dry Vocals vs Vocal FX)
    def _s2_out(st: dict, files: list[Path]) -> None:
        dry_path: Optional[Path] = None
        fx_path: Optional[Path] = None
        for p in files:
            lower = p.stem.lower()
            if "noreverb" in lower or "dry" in lower or "no_reverb" in lower:
                dry_path = p
            elif "reverb" in lower or "wet" in lower:
                fx_path = p
        if fx_path and fx_path.exists():
            shutil.move(str(fx_path), str(st["final_dir"] / "vocal_fx.wav"))
        if is_ultra:
            if dry_path and dry_path.exists():
                dry_u = st["entry"]["out_dir"] / f"{st['entry']['job_id']}_dry.wav"
                shutil.move(str(dry_path), str(dry_u))
                st["dry_vocals"] = dry_u
        else:
            src_v = dry_path if (dry_path and dry_path.exists()) else st["dry_vocals"]
            if src_v and src_v.exists():
                shutil.move(str(src_v), str(st["final_dir"] / "vocals.wav"))

    if not is_ultra:
        _run_wave_stage(
            ROFORMER_DEREVERB_MODEL,
            "s2_dereverb",
            68,
            94,
            "Stage 2/2: Dry Vocals vs Vocal FX",
            lambda st: st.get("dry_vocals"),
            _s2_out,
        )
    else:
        # STAGE 5 handler (Wind/Brass vs Synths — only ~0.4 GB VRAM, completely independent of Vocals!)
        def _s5_out(st: dict, files: list[Path]) -> None:
            other_saved = False
            for p in files:
                lower = p.stem.lower()
                if "(no woodwinds)" in lower or "no wind" in lower:
                    shutil.move(str(p), str(st["final_dir"] / "other.wav"))
                    other_saved = True
                elif "(woodwinds)" in lower or "(wind)" in lower:
                    shutil.move(str(p), str(st["final_dir"] / "wind_brass.wav"))
            if not other_saved and st.get("other_src") and st["other_src"].exists():
                shutil.move(str(st["other_src"]), str(st["final_dir"] / "other.wav"))

        # DUAL CONCURRENT GPU PHASE A: De-Reverb (~1.4 GB) || Wind/Brass (~0.4 GB) SIMULTANEOUSLY!
        _run_dual_gpu_stages(
            lambda: _run_wave_stage(
                ROFORMER_DEREVERB_MODEL,
                "s2_dereverb",
                38,
                64,
                "Parallel GPU: De-Reverb + Wind/Brass",
                lambda st: st.get("dry_vocals"),
                _s2_out,
                batch_size=6,
            ),
            lambda: _run_wave_stage(
                VR_WIND_MODEL,
                "s5_wind",
                38,
                64,
                "Parallel GPU: Wind/Brass + De-Reverb",
                lambda st: st.get("other_src"),
                _s5_out,
                batch_size=6,
            ),
        )

        # STAGE 3 handler (Lead vs Backing Vocals)
        def _s3_out(st: dict, files: list[Path]) -> None:
            lead_found = False
            for p in files:
                lower = p.stem.lower()
                if "(instrumental)" in lower or "backing" in lower:
                    shutil.move(str(p), str(st["final_dir"] / "backing_vocals.wav"))
                elif "(vocals)" in lower or "lead" in lower:
                    shutil.move(str(p), str(st["final_dir"] / "vocals.wav"))
                    lead_found = True
            if not lead_found and st.get("dry_vocals") and st["dry_vocals"].exists():
                shutil.move(str(st["dry_vocals"]), str(st["final_dir"] / "vocals.wav"))

        # STAGE 4 handler (MDX23C 6-Piece Drum Split: Kick, Snare, Hi-Hat, Toms, Ride, Crash)
        def _s4_out(st: dict, files: list[Path]) -> None:
            drum_map_rules = [
                ("kick", ("(kick)", "_kick")),
                ("snare", ("(snare)", "_snare")),
                ("hihat", ("(hh)", "(hihat)", "_hh", "_hihat")),
                ("toms", ("(toms)", "(tom)", "_toms", "_tom")),
                ("ride", ("(ride)", "_ride")),
                ("crash", ("(crash)", "_crash")),
            ]
            produced = 0
            for p in files:
                lower = p.stem.lower()
                for target_name, tokens in drum_map_rules:
                    if any(tok in lower for tok in tokens):
                        shutil.move(str(p), str(st["final_dir"] / f"{target_name}.wav"))
                        produced += 1
                        break
            if produced == 0 and st.get("drums_src") and st["drums_src"].exists():
                shutil.move(str(st["drums_src"]), str(st["final_dir"] / "drums.wav"))

        # DUAL CONCURRENT GPU PHASE B: Karaoke Vocals (~1.4 GB) || 6-Piece DrumSep (~0.9 GB) SIMULTANEOUSLY!
        _run_dual_gpu_stages(
            lambda: _run_wave_stage(
                ROFORMER_KARAOKE_MODEL,
                "s3_karaoke",
                66,
                94,
                "Parallel GPU: Lead/Backing + 6-Piece Drums",
                lambda st: st.get("dry_vocals"),
                _s3_out,
                batch_size=6,
            ),
            lambda: _run_wave_stage(
                MDX23C_DRUMSEP_MODEL,
                "s4_drumsep",
                66,
                94,
                "Parallel GPU: 6-Piece Drums + Lead/Backing",
                lambda st: st.get("drums_src"),
                _s4_out,
                batch_size=6,
            ),
        )

    for st in _active_items():
        st["entry"]["result_dir"] = st["final_dir"]


def run_studio_pro_sync(
    wav_path: Path,
    out_dir: Path,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> Path:
    err_box: list[Exception] = []
    entry: dict = {
        "job_id": uuid.uuid4().hex[:8],
        "wav_path": wav_path,
        "out_dir": out_dir,
        "is_cancelled": lambda: False,
        "on_progress": on_progress or (lambda _p, _s: None),
        "on_error": lambda exc: err_box.append(exc),
        "result_dir": None,
    }
    run_studio_wave_sync("studio_pro", [entry])
    if err_box:
        raise err_box[0]
    if not entry["result_dir"]:
        raise RuntimeError("Studio Pro separation produced no output.")
    return entry["result_dir"]


def run_studio_ultra_sync(
    wav_path: Path,
    out_dir: Path,
    on_progress: Optional[Callable[[int, str], None]] = None,
) -> Path:
    err_box: list[Exception] = []
    entry: dict = {
        "job_id": uuid.uuid4().hex[:8],
        "wav_path": wav_path,
        "out_dir": out_dir,
        "is_cancelled": lambda: False,
        "on_progress": on_progress or (lambda _p, _s: None),
        "on_error": lambda exc: err_box.append(exc),
        "result_dir": None,
    }
    run_studio_wave_sync("studio_ultra", [entry])
    if err_box:
        raise err_box[0]
    if not entry["result_dir"]:
        raise RuntimeError("Studio Ultra separation produced no output.")
    return entry["result_dir"]


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, JobResponse] = {}
        self._gpu_lock = asyncio.Lock()
        self._analysis_locks: dict[str, asyncio.Lock] = {}
        self._lyrics_locks: dict[str, asyncio.Lock] = {}
        self._wave_pending: dict[str, list[dict]] = {"studio_ultra": [], "studio_pro": []}
        self._wave_runners: dict[str, Optional[asyncio.Task]] = {"studio_ultra": None, "studio_pro": None}
        self._load_existing_jobs()

    def _has_active_separation_jobs(self) -> bool:
        return any(j.status in ("queued", "extracting", "separating") for j in self._jobs.values())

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
        """
        Quietly pre-process missing v3 lyrics & NNLS chords for older completed songs in background.
        NEVER acquires `_gpu_lock`, and immediately yields whenever any user separation job is active!
        """
        await asyncio.sleep(3.0)
        for job in self.list_jobs():
            if job.status != "done":
                continue
            job_dir = self._job_dir(job.job_id)
            if not (job_dir / "stems").exists():
                continue
            while self._has_active_separation_jobs() or self._gpu_lock.locked():
                await asyncio.sleep(2.5)
            try:
                cached_an = load_cached_analysis(job_dir)
                if cached_an is None or cached_an.get("mode") != ANALYSIS_MODE_VERSION:
                    await self.ensure_analysis(job.job_id)
            except Exception:
                pass
            while self._has_active_separation_jobs() or self._gpu_lock.locked():
                await asyncio.sleep(2.5)
            try:
                cached_ly = load_cached_lyrics(job_dir)
                if cached_ly is None or cached_ly.get("version") != LYRICS_SCHEMA_VERSION:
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

    async def _finalize_stems_and_ai(
        self,
        job_id: str,
        stems_src_dir: Path,
        demucs_out: Path,
        wav_path: Path,
        final_stems_dir: Path,
    ) -> None:
        """Move stems, clean temp files, and run CPU Chords + Neural Lyrics concurrently without holding GPU lock."""
        job = self._jobs.get(job_id)
        if not job or job.status == "error":
            return

        def update(status: Optional[str] = None, progress: Optional[int] = None, stage: Optional[str] = None) -> None:
            if status is not None:
                job.status = status  # type: ignore
            if progress is not None:
                job.progress = progress
            if stage is not None:
                job.stage = stage
            self._save_job(job)

        update(progress=95, stage="Finalizing stems")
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

        shutil.rmtree(demucs_out, ignore_errors=True)
        if wav_path.exists():
            wav_path.unlink(missing_ok=True)

        job.stems = stem_infos
        self._save_job(job)

        # Run NNLS Chords (CPU) & RTX Neural Vocal-Synced Lyrics concurrently — NEVER holds `_gpu_lock`!
        update(progress=97, stage="Analyzing Chords & Vocal-Synced Lyrics (AI)...")

        async def _safe_analysis() -> None:
            try:
                await self.ensure_analysis(job_id)
            except Exception:
                pass

        async def _safe_lyrics() -> None:
            try:
                await self.ensure_lyrics(job_id)
            except Exception:
                pass

        await asyncio.gather(_safe_analysis(), _safe_lyrics())
        if job.status != "error":
            update(status="done", progress=100, stage="Completed")

    async def _drain_studio_wave(self, model: JobModel) -> None:
        """
        Coalesce sibling bulk-dropped songs into a single Stage-Batched RTX GPU Wave so
        each model loads ONCE instead of N times, keeping GPU utilization pinned at ~95-99%!
        """
        try:
            # Brief coalesce window so parallel FFmpeg extractions from a bulk select finish together
            waited = 0.0
            while waited < 2.2:
                still_extracting = any(
                    j.model == model and j.status in ("queued", "extracting")
                    for j in self._jobs.values()
                )
                if not still_extracting and waited >= 0.35:
                    break
                await asyncio.sleep(0.25)
                waited += 0.25

            while self._wave_pending[model]:
                batch = self._wave_pending[model][:MAX_WAVE_SIZE]
                del self._wave_pending[model][:MAX_WAVE_SIZE]
                batch = [b for b in batch if not b["is_cancelled"]()]
                if not batch:
                    continue

                loop = asyncio.get_running_loop()
                early_bg_tasks: list[asyncio.Task] = []

                def _schedule_early_ai(target_jid: str, early_stems_dir: Path) -> None:
                    """Fired right after Stage 1 while GPU runs Stages 2-5: overlaps CPU Chords + Cloud Whisper!"""
                    j_obj = self._jobs.get(target_jid)
                    if not j_obj or j_obj.status == "error":
                        return
                    j_dir = self._job_dir(target_jid)
                    dur = float(j_obj.duration or 180.0)

                    async def _run_early() -> None:
                        async def _early_chords() -> None:
                            try:
                                async with self._get_analysis_lock(target_jid):
                                    cached = load_cached_analysis(j_dir)
                                    if cached is None or cached.get("mode") != ANALYSIS_MODE_VERSION:
                                        await asyncio.to_thread(analyze_job_harmony_sync, j_dir, early_stems_dir, dur)
                            except Exception:
                                pass

                        async def _early_whisper() -> None:
                            try:
                                await asyncio.to_thread(
                                    transcribe_vocal_chunks_groq,
                                    j_dir,
                                    dur,
                                    False,
                                    early_stems_dir,
                                )
                            except Exception:
                                pass

                        await asyncio.gather(_early_chords(), _early_whisper())

                    def _spawn() -> None:
                        early_bg_tasks.append(asyncio.create_task(_run_early()))

                    loop.call_soon_threadsafe(_spawn)

                for item in batch:
                    jid_cap = item["job_id"]
                    item["on_stage1_ready"] = lambda early_dir, jid=jid_cap: _schedule_early_ai(jid, early_dir)

                async with self._gpu_lock:
                    await asyncio.to_thread(run_studio_wave_sync, model, batch)

                # Wait briefly for any still-running early CPU/Cloud tasks BEFORE deleting demucs_out/early_stems!
                if early_bg_tasks:
                    await asyncio.gather(*early_bg_tasks, return_exceptions=True)

                # GPU lock is now FREE! Finalize stems + instant 20ms MMS_FA lyrics polish for ALL songs IN PARALLEL!
                finalize_tasks = []
                for item in batch:
                    if item["is_cancelled"]() or item.get("error"):
                        continue
                    if item.get("result_dir"):
                        finalize_tasks.append(
                            asyncio.create_task(
                                self._finalize_stems_and_ai(
                                    item["job_id"],
                                    item["result_dir"],
                                    item["out_dir"],
                                    item["wav_path"],
                                    item["final_stems_dir"],
                                )
                            )
                        )
                if finalize_tasks:
                    await asyncio.gather(*finalize_tasks, return_exceptions=True)
        finally:
            self._wave_runners[model] = None
            # If new jobs arrived right as we finished, immediately spawn the next wave!
            if self._wave_pending[model]:
                self._wave_runners[model] = asyncio.create_task(self._drain_studio_wave(model))

    async def process_job(self, job_id: str, input_path: Path) -> None:
        job = self._jobs[job_id]
        job_dir = self._job_dir(job_id)
        wav_path = job_dir / "source.wav"
        demucs_out = job_dir / "demucs_out"
        final_stems_dir = job_dir / "stems"
        final_stems_dir.mkdir(exist_ok=True)
        demucs_out.mkdir(exist_ok=True)

        def update(
            status: Optional[str] = None,
            progress: Optional[int] = None,
            stage: Optional[str] = None,
        ) -> None:
            if job.status == "error" and status != "error":
                return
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
            if job.status == "error":
                return

            if job.model in ("studio_ultra", "studio_pro"):
                update(status="separating", progress=15, stage="Joining RTX GPU Wave...")

                def _on_err(exc: Exception) -> None:
                    job.error = str(exc)
                    update(status="error", stage="Failed")

                wave_item: dict = {
                    "job_id": job_id,
                    "wav_path": wav_path,
                    "out_dir": demucs_out,
                    "final_stems_dir": final_stems_dir,
                    "is_cancelled": lambda: self._jobs.get(job_id) is None or self._jobs[job_id].status == "error",
                    "on_progress": lambda pct, stg: update(progress=pct, stage=stg),
                    "on_error": _on_err,
                    "result_dir": None,
                }
                self._wave_pending[job.model].append(wave_item)
                runner = self._wave_runners.get(job.model)
                if runner is None or runner.done():
                    self._wave_runners[job.model] = asyncio.create_task(self._drain_studio_wave(job.model))
                return

            # Demucs models (htdemucs / htdemucs_6s): single-worker GPU lock + --segment 6 per AGENTS.md
            update(status="separating", progress=15, stage="Waiting for GPU")
            async with self._gpu_lock:
                update(status="separating", progress=15, stage=f"Loading {job.model} on GPU")
                stems_src_dir = await asyncio.to_thread(
                    run_demucs_sync,
                    wav_path,
                    demucs_out,
                    job.model,
                    lambda pct, stg: update(progress=pct, stage=stg),
                )

            await self._finalize_stems_and_ai(job_id, stems_src_dir, demucs_out, wav_path, final_stems_dir)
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
