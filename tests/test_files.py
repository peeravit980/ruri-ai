"""Unit tests for read-only file discovery and search (src/eyes/files.py)."""

from __future__ import annotations

from pathlib import Path

from eyes import (
    DriveInfo,
    FileEntry,
    FileSearchResult,
    get_quick_locations,
    list_directory,
    list_drives,
    search_files,
)


def test_list_drives() -> None:
    drives = list_drives()
    assert isinstance(drives, list)
    assert len(drives) >= 1
    for drive in drives:
        assert isinstance(drive, DriveInfo)
        assert drive.total_gb >= 0
        assert drive.free_gb >= 0


def test_get_quick_locations() -> None:
    locs = get_quick_locations()
    assert isinstance(locs, dict)
    for label, path_str in locs.items():
        assert isinstance(label, str)
        assert Path(path_str).exists()


def test_list_directory_sorting_and_hidden(tmp_path: Path) -> None:
    (tmp_path / "z_file.txt").write_text("hello", encoding="utf-8")
    (tmp_path / "a_file.txt").write_text("world", encoding="utf-8")
    (tmp_path / "b_folder").mkdir()
    (tmp_path / ".hidden").write_text("secret", encoding="utf-8")

    visible = list_directory(tmp_path, include_hidden=False)
    assert [e.name for e in visible] == ["b_folder", "a_file.txt", "z_file.txt"]
    assert visible[0].is_dir is True
    assert visible[1].extension == ".txt"
    assert visible[1].size_bytes == 5

    all_entries = list_directory(tmp_path, include_hidden=True)
    assert ".hidden" in [e.name for e in all_entries]


def test_search_files_by_name_extension_and_limit(tmp_path: Path) -> None:
    sub = tmp_path / "docs"
    sub.mkdir()
    (sub / "report_2026.pdf").write_bytes(b"%PDF-1.4")
    (sub / "report_notes.txt").write_text("notes", encoding="utf-8")
    (tmp_path / "other.txt").write_text("other", encoding="utf-8")
    # Ignored directory by default
    ignored = tmp_path / "node_modules"
    ignored.mkdir()
    (ignored / "report_ignored.pdf").write_bytes(b"%PDF")

    res_pdf = search_files("report", roots=[tmp_path], extension="pdf")
    assert isinstance(res_pdf, FileSearchResult)
    assert res_pdf.total_found == 1
    assert res_pdf.truncated is False
    assert res_pdf.entries[0].name == "report_2026.pdf"

    res_limit = search_files("", roots=[tmp_path], max_results=2)
    assert res_limit.total_found == 2
    assert res_limit.truncated is True
    for entry in res_limit.entries:
        assert isinstance(entry, FileEntry)
