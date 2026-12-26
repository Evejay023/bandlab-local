import asyncio
import subprocess
import sys
from pathlib import Path

from models import ExportRequest, ExportStemConfig
from pipeline import check_cuda, check_ffmpeg, job_manager


async def main() -> None:
    print("1. Checking environment...")
    cuda_ok, gpu_name = check_cuda()
    ffmpeg_ok = check_ffmpeg()
    print(f"   CUDA: {cuda_ok} ({gpu_name})")
    print(f"   FFmpeg: {ffmpeg_ok}")
    assert ffmpeg_ok, "FFmpeg is required!"

    print("2. Synthesizing 5-second test MP4 video with audio...")
    test_dir = Path(__file__).resolve().parent / "storage" / "_test_tmp"
    test_dir.mkdir(parents=True, exist_ok=True)
    test_mp4 = test_dir / "sample_song.mp4"

    cmd = [
        "ffmpeg",
        "-y",
        "-f", "lavfi", "-i", "color=c=black:s=320x240:d=5",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
        "-c:v", "libx264", "-t", "5", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        str(test_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    assert res.returncode == 0, f"Failed to synthesize MP4: {res.stderr[-300:]}"

    print("3. Running full Demucs htdemucs_6s pipeline on test MP4...")
    job, job_dir = job_manager.create_job(filename="sample_song.mp4", model="htdemucs_6s")
    upload_path = job_dir / "upload.mp4"
    upload_path.write_bytes(test_mp4.read_bytes())

    await job_manager.process_job(job.job_id, upload_path)
    final_job = job_manager.get_job(job.job_id)
    assert final_job is not None
    print(f"   Job status: {final_job.status} | Stage: {final_job.stage} | Error: {final_job.error}")
    assert final_job.status == "done", f"Job failed: {final_job.error}"

    stem_names = [s.name for s in final_job.stems]
    print(f"   Stems produced ({len(stem_names)}): {stem_names}")
    assert len(stem_names) == 6, f"Expected 6 stems, got {stem_names}"

    print("4. Testing FFmpeg trim & mixdown export (1.0s -> 3.5s, drums + bass + other)...")
    req = ExportRequest(
        start_sec=1.0,
        end_sec=3.5,
        format="mp3",
        stems=[
            ExportStemConfig(name="drums", volume=1.0),
            ExportStemConfig(name="bass", volume=1.0),
            ExportStemConfig(name="other", volume=0.8),
        ],
    )
    out_path, media_type, dl_name = job_manager.export_trimmed_mix_sync(job.job_id, req)
    print(f"   Exported: {out_path} ({out_path.stat().st_size} bytes, {media_type}, {dl_name})")
    assert out_path.exists() and out_path.stat().st_size > 1000

    print("\nALL BACKEND E2E CHECKS PASSED!")


if __name__ == "__main__":
    asyncio.run(main())
