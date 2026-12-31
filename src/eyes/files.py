"""Read-only computer-wide file discovery and search utilities for Eyes."""

from __future__ import annotations

import ctypes
import os
import shutil
import string
import sys
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

_DEFAULT_SKIP_DIRS = {
    "$recycle.bin",
    "system volume information",
    "windows",
    "winsxs",
    "programdata",
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
}


class DriveInfo(BaseModel):
    """Metadata describing a mounted logical drive."""

    letter: str
    total_gb: float
    free_gb: float


class FileEntry(BaseModel):
    """Metadata describing a single file or directory."""

    name: str
    path: str
    parent: str
    is_dir: bool
    size_bytes: int
    modified_utc: str
    extension: str


class FileSearchResult(BaseModel):
    """Result payload returned from a file search."""

    query: str
    roots: list[str]
    total_found: int
    truncated: bool
    entries: list[FileEntry]


def _entry_from_direntry(de: os.DirEntry[str]) -> FileEntry | None:
    try:
        is_dir = de.is_dir(follow_symlinks=False)
        stat = de.stat(follow_symlinks=False)
        full_path = os.path.normpath(de.path)
        name = de.name
        ext = "" if is_dir else os.path.splitext(name)[1].lower()
        return FileEntry(
            name=name,
            path=full_path,
            parent=os.path.dirname(full_path),
            is_dir=is_dir,
            size_bytes=0 if is_dir else int(stat.st_size),
            modified_utc=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            extension=ext,
        )
    except OSError:
        return None


def list_drives() -> list[DriveInfo]:
    """List accessible logical drives with total and free space in GB."""
    drives: list[DriveInfo] = []
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        kernel32.GetLogicalDrives.argtypes = []
        kernel32.GetLogicalDrives.restype = ctypes.c_uint32
        mask = int(kernel32.GetLogicalDrives())
        candidates = [f"{letter}:\\" for idx, letter in enumerate(string.ascii_uppercase) if mask & (1 << idx)]
    else:
        candidates = ["/"]

    for root in candidates:
        try:
            usage = shutil.disk_usage(root)
            drives.append(
                DriveInfo(
                    letter=root,
                    total_gb=round(usage.total / (1024 ** 3), 2),
                    free_gb=round(usage.free / (1024 ** 3), 2),
                )
            )
        except OSError:
            continue
    return drives


def get_quick_locations() -> dict[str, str]:
    """Return existing standard user directories for quick browsing/searching."""
    home = Path.home()
    candidates = {
        "Desktop": home / "Desktop",
        "Documents": home / "Documents",
        "Downloads": home / "Downloads",
        "Pictures": home / "Pictures",
        "Home": home,
    }
    return {label: str(path) for label, path in candidates.items() if path.exists() and path.is_dir()}


def list_directory(
    path: str | Path,
    include_hidden: bool = False,
    max_entries: int = 500,
) -> list[FileEntry]:
    """List direct children of a directory, sorted with folders first."""
    target = Path(path)
    if not target.exists() or not target.is_dir():
        return []

    entries: list[FileEntry] = []
    try:
        with os.scandir(target) as it:
            for de in it:
                if not include_hidden and de.name.startswith("."):
                    continue
                entry = _entry_from_direntry(de)
                if entry is not None:
                    entries.append(entry)
    except (PermissionError, OSError):
        return []

    entries.sort(key=lambda e: (not e.is_dir, e.name.casefold()))
    if max_entries > 0:
        return entries[:max_entries]
    return entries


def _normalize_extension(extension: str | None) -> str | None:
    if not extension:
        return None
    ext = extension.strip().lower()
    if not ext:
        return None
    if not ext.startswith("."):
        ext = f".{ext}"
    return ext


def search_files(
    query: str,
    roots: list[str | Path] | None = None,
    extension: str | None = None,
    max_results: int = 100,
    max_depth: int = 8,
    include_system_dirs: bool = False,
) -> FileSearchResult:
    """Search files and folders across specified roots or all accessible drives (BFS, read-only)."""
    query_needle = query.strip().casefold()
    ext_needle = _normalize_extension(extension)

    if roots is None:
        resolved_roots = [d.letter for d in list_drives()]
    else:
        resolved_roots = [str(Path(r)) for r in roots if Path(r).exists()]

    results: list[FileEntry] = []
    truncated = False

    if max_results <= 0 or max_depth < 0:
        return FileSearchResult(
            query=query,
            roots=resolved_roots,
            total_found=0,
            truncated=False,
            entries=[],
        )

    queue: deque[tuple[str, int]] = deque((root, 0) for root in resolved_roots)
    visited: set[str] = set()

    while queue and not truncated:
        current_dir, depth = queue.popleft()
        norm_dir = os.path.normcase(os.path.normpath(current_dir))
        if norm_dir in visited:
            continue
        visited.add(norm_dir)

        try:
            with os.scandir(current_dir) as it:
                for de in it:
                    name = de.name
                    try:
                        is_dir = de.is_dir(follow_symlinks=False)
                    except OSError:
                        continue

                    if is_dir and not include_system_dirs and name.casefold() in _DEFAULT_SKIP_DIRS:
                        continue

                    ext = "" if is_dir else os.path.splitext(name)[1].lower()
                    name_ok = (not query_needle) or (query_needle in name.casefold())
                    ext_ok = (ext_needle is None) or (not is_dir and ext == ext_needle)

                    if name_ok and ext_ok:
                        entry = _entry_from_direntry(de)
                        if entry is not None:
                            results.append(entry)
                            if len(results) >= max_results:
                                truncated = True
                                break

                    if is_dir and depth < max_depth:
                        queue.append((de.path, depth + 1))
        except (PermissionError, OSError):
            continue

    return FileSearchResult(
        query=query,
        roots=resolved_roots,
        total_found=len(results),
        truncated=truncated,
        entries=results,
    )
