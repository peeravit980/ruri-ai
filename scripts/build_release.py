"""Build a clean, shareable Windows distribution ZIP for Ruri AI."""

from __future__ import annotations

import argparse
from pathlib import Path
import zipfile

DEFAULT_VERSION = "1.0.0"
ARCHIVE_ROOT_NAME = "Ruri-AI"
INCLUDED_ROOT_FILES = (
    "pyproject.toml",
    "README.md",
    "Install_Ruri_AI.py",
    "Ruri_AI.pyw",
    "Install_Ruri_AI.bat",
    "Ruri_AI.bat",
    "launch_app.bat",
)
EXCLUDED_DIR_NAMES = {
    "__pycache__",
    ".pytest_cache",
    ".venv",
    ".voice_bridge",
    "build",
    "dist",
    "release",
    "tests",
    ".git",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".pyd"}


def build_release_zip(
    project_root: Path,
    output_zip: Path | None = None,
    version: str = DEFAULT_VERSION,
) -> Path:
    """Package Ruri AI into a clean portable ZIP without private/runtime files."""
    root = Path(project_root).resolve()
    target_zip = (
        Path(output_zip).resolve()
        if output_zip is not None
        else root / "release" / f"Ruri-AI-v{version}-Windows.zip"
    )
    target_zip.parent.mkdir(parents=True, exist_ok=True)

    icon_file = root / "assets" / "app_icon.ico"
    src_dir = root / "src"

    with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        # Root launcher, installer, docs, and metadata
        for rel_name in INCLUDED_ROOT_FILES:
            fpath = root / rel_name
            if fpath.is_file():
                zf.write(fpath, arcname=f"{ARCHIVE_ROOT_NAME}/{rel_name}")

        # Application icon
        if icon_file.is_file():
            zf.write(icon_file, arcname=f"{ARCHIVE_ROOT_NAME}/assets/app_icon.ico")

        # Source tree (excluding caches & compiled bytecode)
        if src_dir.is_dir():
            for path in sorted(src_dir.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(root)
                if any(part in EXCLUDED_DIR_NAMES for part in rel.parts):
                    continue
                if path.suffix.lower() in EXCLUDED_SUFFIXES:
                    continue
                zf.write(path, arcname=f"{ARCHIVE_ROOT_NAME}/{rel.as_posix()}")

    return target_zip


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Ruri AI Windows release ZIP.")
    parser.add_argument("--version", default=DEFAULT_VERSION, help="Release version string.")
    parser.add_argument("--output", type=Path, default=None, help="Optional output ZIP path.")
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[1]
    zip_path = build_release_zip(project_root, output_zip=args.output, version=args.version)
    with zipfile.ZipFile(zip_path, "r") as zf:
        count = len(zf.namelist())
    size_kb = zip_path.stat().st_size / 1024.0
    print(f"Built: {zip_path}")
    print(f"Entries: {count} | Size: {size_kb:.1f} KB")


if __name__ == "__main__":
    main()
