import json
import re
from pathlib import Path
from typing import Optional

from models import LibraryFolder, LocalTrackItem
from pipeline import ALLOWED_EXTENSIONS, BASE_DIR

LIBRARY_CONFIG_PATH = BASE_DIR / "library_config.json"


def _default_folders() -> list[dict[str, str]]:
    home = Path.home()
    return [
        {"id": "desktop-music", "name": "Desktop Music", "path": str(home / "Desktop" / "Music")},
        {"id": "downloads", "name": "Downloads", "path": str(home / "Downloads")},
    ]


def load_folder_configs() -> list[dict[str, str]]:
    if not LIBRARY_CONFIG_PATH.exists():
        defaults = _default_folders()
        save_folder_configs(defaults)
        return defaults
    try:
        data = json.loads(LIBRARY_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list) and data:
            return data
    except Exception:
        pass
    defaults = _default_folders()
    save_folder_configs(defaults)
    return defaults


def save_folder_configs(folders: list[dict[str, str]]) -> None:
    LIBRARY_CONFIG_PATH.write_text(json.dumps(folders, indent=2), encoding="utf-8")


def add_folder_config(raw_path: str, name: Optional[str] = None) -> list[dict[str, str]]:
    cleaned = raw_path.strip().strip('"').strip("'")
    if not cleaned:
        raise ValueError("Folder path cannot be empty.")
    resolved = str(Path(cleaned).expanduser())
    folders = load_folder_configs()
    if any(Path(f["path"]).resolve() == Path(resolved).resolve() for f in folders):
        return folders
    label = (name or "").strip() or Path(resolved).name or resolved
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") or "folder"
    folder_id = f"{slug}-{len(folders) + 1}"
    folders.append({"id": folder_id, "name": label, "path": resolved})
    save_folder_configs(folders)
    return folders


def remove_folder_config(folder_id: str) -> list[dict[str, str]]:
    folders = [f for f in load_folder_configs() if f.get("id") != folder_id]
    save_folder_configs(folders)
    return folders


def scan_library() -> list[LibraryFolder]:
    result: list[LibraryFolder] = []
    for cfg in load_folder_configs():
        folder_path = Path(cfg["path"]).expanduser()
        exists = folder_path.exists() and folder_path.is_dir()
        items: list[LocalTrackItem] = []
        if exists:
            try:
                for entry in folder_path.iterdir():
                    if not entry.is_file():
                        continue
                    ext = entry.suffix.lower()
                    if ext not in ALLOWED_EXTENSIONS:
                        continue
                    try:
                        stat = entry.stat()
                        items.append(
                            LocalTrackItem(
                                name=entry.name,
                                path=str(entry.resolve()),
                                ext=ext.lstrip("."),
                                size_bytes=stat.st_size,
                                modified=stat.st_mtime,
                            )
                        )
                    except OSError:
                        continue
            except OSError:
                pass
        items.sort(key=lambda x: x.modified, reverse=True)
        result.append(
            LibraryFolder(
                id=cfg["id"],
                name=cfg["name"],
                path=str(folder_path),
                exists=exists,
                files=items[:200],
            )
        )
    return result


def validate_library_file(file_path: str) -> Path:
    candidate = Path(file_path).expanduser().resolve()
    if not candidate.exists() or not candidate.is_file():
        raise ValueError("Selected music file does not exist.")
    if candidate.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file format '{candidate.suffix}'.")

    allowed_roots = [Path(cfg["path"]).expanduser().resolve() for cfg in load_folder_configs()]
    if not any(root == candidate.parent or root in candidate.parents for root in allowed_roots):
        raise ValueError("File is outside configured library folders.")
    return candidate
