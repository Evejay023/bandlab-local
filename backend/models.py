from typing import Literal, Optional
from pydantic import BaseModel, Field


JobStatus = Literal["queued", "extracting", "separating", "done", "error"]
JobModel = Literal["studio_ultra", "studio_pro", "htdemucs_6s", "htdemucs"]


class StemInfo(BaseModel):
    name: str
    url: str


class JobCreateResponse(BaseModel):
    job_id: str
    status: JobStatus
    filename: str
    model: JobModel


class JobResponse(BaseModel):
    job_id: str
    status: JobStatus
    progress: int = Field(ge=0, le=100, default=0)
    stage: str = "Queued"
    filename: str
    model: JobModel
    duration: Optional[float] = None
    stems: list[StemInfo] = Field(default_factory=list)
    error: Optional[str] = None
    created_at: float = 0.0


class ExportStemConfig(BaseModel):
    name: str
    volume: float = Field(ge=0.0, le=2.0, default=1.0)


class ExportRequest(BaseModel):
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    format: Literal["mp3", "wav"] = "mp3"
    stems: list[ExportStemConfig] = Field(min_length=1)
    transpose_semitones: int = Field(ge=-12, le=12, default=0)
    keep_drums_natural: bool = True


class HealthResponse(BaseModel):
    status: str
    cuda_available: bool
    gpu_name: Optional[str] = None
    ffmpeg_available: bool


class LocalTrackItem(BaseModel):
    name: str
    path: str
    ext: str
    size_bytes: int
    modified: float


class LibraryFolder(BaseModel):
    id: str
    name: str
    path: str
    exists: bool
    files: list[LocalTrackItem] = Field(default_factory=list)


class LibraryResponse(BaseModel):
    folders: list[LibraryFolder]


class AddFolderRequest(BaseModel):
    path: str
    name: Optional[str] = None


class LocalJobRequest(BaseModel):
    file_path: str
    model: JobModel = "studio_pro"
