# Copyright (c) 2026-2027 Corey Goldberg
# SPDX-License-Identifier: MIT


"""Tests for treex."""

import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

import treex.treex as treex


def _init_git_repo(path):
    subprocess.run(
        ["git", "init"],
        cwd=path,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )


def _commit_git_changes(path):
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "add", "."],
        cwd=path,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-m",
            "init",
        ],
        cwd=path,
        check=True,
        capture_output=True,
    )


class TestFormatSize:
    def test_bytes(self):
        assert treex._format_size(0) == "0 B"
        assert treex._format_size(512) == "512 B"
        assert treex._format_size(1023) == "1023 B"

    def test_kilobytes(self):
        assert treex._format_size(1024) == "1.0 KB"
        assert treex._format_size(1536) == "1.5 KB"

    def test_megabytes(self):
        assert treex._format_size(1024 * 1024) == "1.0 MB"
        assert treex._format_size(5 * 1024 * 1024) == "5.0 MB"

    def test_gigabytes(self):
        assert treex._format_size(1024**3) == "1.0 GB"

    def test_terabytes(self):
        assert treex._format_size(1024**4) == "1.0 TB"


class TestFormatModified:
    def test_timestamp(self):
        timestamp = datetime(2026, 9, 16, 14, 32).timestamp()
        assert treex._format_modified(timestamp) == "2026-09-16 14:32"


class TestColorize:
    def test_directory_color(self):
        expected = f"{treex.DIR_COLOR}src{treex.RESET}"
        assert treex._colorize("src", "directory", False, True) == expected

    def test_executable_color(self):
        expected = f"{treex.EXE_COLOR}script.sh{treex.RESET}"
        assert treex._colorize("script.sh", "file", True, True) == expected

    def test_regular_file_has_no_color(self):
        assert treex._colorize("file.txt", "file", False, True) == "file.txt"

    def test_color_disabled(self):
        assert treex._colorize("src", "directory", False, False) == "src"


class TestIsBinaryFile:
    def test_empty_file_is_not_binary(self, tmp_path):
        path = tmp_path / "empty"
        path.write_bytes(b"")
        assert treex._is_binary_file(path) is False

    def test_text_file_is_not_binary(self, tmp_path):
        path = tmp_path / "hello.txt"
        path.write_text("Hello, world!\nThis is text.\n", encoding="utf-8")
        assert treex._is_binary_file(path) is False

    def test_utf8_file_is_not_binary(self, tmp_path):
        path = tmp_path / "unicode.txt"
        path.write_text("Hello 🌎\nCafé\n日本語\n", encoding="utf-8")
        assert treex._is_binary_file(path) is False

    def test_null_byte_is_binary(self, tmp_path):
        path = tmp_path / "binary"
        path.write_bytes(b"hello\x00world")
        assert treex._is_binary_file(path) is True

    def test_invalid_utf8_is_binary(self, tmp_path):
        path = tmp_path / "binary"
        path.write_bytes(b"\xff\xfe\xfd")
        assert treex._is_binary_file(path) is True

    def test_missing_file_is_binary(self, tmp_path):
        path = tmp_path / "does-not-exist"
        assert treex._is_binary_file(path) is True


class TestCountLines:
    def test_empty_file(self, tmp_path):
        path = tmp_path / "empty"
        path.write_bytes(b"")
        assert treex._count_lines(path) == 0

    def test_single_line_with_newline(self, tmp_path):
        path = tmp_path / "file.txt"
        path.write_bytes(b"hello\n")
        assert treex._count_lines(path) == 1

    def test_multiple_lines(self, tmp_path):
        path = tmp_path / "file.txt"
        path.write_bytes(b"one\ntwo\nthree\n")
        assert treex._count_lines(path) == 3

    def test_last_line_without_newline(self, tmp_path):
        path = tmp_path / "file.txt"
        path.write_bytes(b"one\ntwo\nthree")
        assert treex._count_lines(path) == 3

    def test_missing_file(self, tmp_path):
        path = tmp_path / "does-not-exist"
        assert treex._count_lines(path) is None


class TestFileMetadata:
    def test_text_file(self, tmp_path):
        path = tmp_path / "file.txt"
        path.write_bytes(b"one\ntwo\nthree\n")
        size, info, raw_size, modified = treex._file_metadata(path)
        assert size == "14 B"
        assert info == "3 lines"
        assert raw_size == 14
        assert modified is not None

    def test_binary_file(self, tmp_path):
        path = tmp_path / "image.bin"
        path.write_bytes(b"\x00\x01\x02\x03")
        size, info, raw_size, modified = treex._file_metadata(path)
        assert size == "4 B"
        assert info == "[binary]"
        assert raw_size == 4
        assert modified is not None

    def test_empty_file(self, tmp_path):
        path = tmp_path / "empty.txt"
        path.write_bytes(b"")
        size, info, raw_size, modified = treex._file_metadata(path)
        assert size == "0 B"
        assert info == "0 lines"
        assert raw_size == 0
        assert modified is not None

    def test_missing_file(self, tmp_path):
        path = tmp_path / "missing.txt"
        size, info, raw_size, modified = treex._file_metadata(path)
        assert size == "?"
        assert info == "[unreadable]"
        assert raw_size == 0
        assert modified is None


class TestGitRepository:
    @staticmethod
    def has_entry(output, name):
        return any(line.strip().split()[1] == name for line in output.splitlines())

    def test_disabled_outside_git_repository(self, tmp_path):
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.enabled is False
        assert git_repo.ignored(tmp_path / "file.txt") is False

    def test_enabled_hides_git_and_ignored_files(self, tmp_path, capsys):
        _init_git_repo(tmp_path)
        (tmp_path / "ignored.txt").write_text("ignored", encoding="utf-8")
        (tmp_path / "README.md").write_text("hello", encoding="utf-8")
        (tmp_path / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
        git_repo = treex.GitRepository(tmp_path)
        treex.print_tree(tmp_path, git_repo=git_repo)
        output = capsys.readouterr().out
        assert not self.has_entry(output, ".git")
        assert self.has_entry(output, ".gitignore")
        assert not self.has_entry(output, "ignored.txt")
        assert self.has_entry(output, "README.md")

    def test_disabled_shows_everything(self, tmp_path, capsys):
        _init_git_repo(tmp_path)
        (tmp_path / "ignored.txt").write_text("ignored", encoding="utf-8")
        (tmp_path / "README.md").write_text("hello", encoding="utf-8")
        (tmp_path / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
        treex.print_tree(tmp_path, git_repo=None)
        output = capsys.readouterr().out
        assert self.has_entry(output, ".git")
        assert self.has_entry(output, ".gitignore")
        assert self.has_entry(output, "ignored.txt")
        assert self.has_entry(output, "README.md")

    def test_detects_git_repository(self, tmp_path):
        _init_git_repo(tmp_path)
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.enabled is True
        assert git_repo.repo_root == tmp_path.resolve()

    def test_does_not_ignore_normal_file(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
        normal_file = tmp_path / "README.md"
        normal_file.write_text("hello", encoding="utf-8")
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored(normal_file) is False

    def test_detects_ignored_file(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
        ignored_file = tmp_path / "debug.log"
        ignored_file.write_text("debug output", encoding="utf-8")
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored(ignored_file) is True

    def test_detects_ignored_directory(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("build/\n", encoding="utf-8")
        build_dir = tmp_path / "build"
        build_dir.mkdir()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored(build_dir) is True

    def test_ignored_many_returns_ignored_paths(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("*.log\nbuild/\n", encoding="utf-8")
        ignored_file = tmp_path / "debug.log"
        ignored_file.touch()
        normal_file = tmp_path / "README.md"
        normal_file.touch()
        ignored_dir = tmp_path / "build"
        ignored_dir.mkdir()
        paths = [ignored_file, normal_file, ignored_dir]
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored_many(paths) == {ignored_file, ignored_dir}

    def test_ignored_many_handles_spaces(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("*.log\nbuild output/\n", encoding="utf-8")
        ignored_file = tmp_path / "debug output.log"
        ignored_file.touch()
        ignored_dir = tmp_path / "build output"
        ignored_dir.mkdir()
        paths = [ignored_file, ignored_dir]
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored_many(paths) == {ignored_file, ignored_dir}

    def test_ignored_many_handles_unicode_filename(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("café-*.txt\n", encoding="utf-8")
        ignored_file = tmp_path / "café-report.txt"
        ignored_file.touch()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored_many([ignored_file]) == {ignored_file}

    @pytest.mark.skipif(
        sys.platform != "linux",
        reason="Requires filesystem support for invalid UTF-8 filenames",
    )
    def test_ignored_many_handles_invalid_utf8_filename(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_bytes(b"invalid-\xff.txt\n")
        ignored_file = tmp_path / os.fsdecode(b"invalid-\xff.txt")
        ignored_file.touch()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.ignored_many([ignored_file]) == {ignored_file}

    def test_missing_git_index(self, tmp_path):
        _init_git_repo(tmp_path)
        # Remove the index to simulate a repository without one.
        index = tmp_path / ".git" / "index"
        index.unlink(missing_ok=True)
        (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
        ignored_file = tmp_path / "debug.log"
        ignored_file.touch()
        normal_file = tmp_path / "README.md"
        normal_file.touch()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.enabled is True
        assert git_repo.ignored(ignored_file) is True
        assert git_repo.ignored(normal_file) is False

    def test_status_many(self, tmp_path):
        _init_git_repo(tmp_path)
        staged_file = tmp_path / "staged.txt"
        unstaged_file = tmp_path / "unstaged.txt"
        staged_file.write_text("original", encoding="utf-8")
        unstaged_file.write_text("original", encoding="utf-8")
        _commit_git_changes(tmp_path)
        staged_file.write_text("staged change", encoding="utf-8")
        subprocess.run(
            ["git", "add", "staged.txt"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        unstaged_file.write_text("unstaged change", encoding="utf-8")
        untracked_file = tmp_path / "untracked.txt"
        untracked_file.touch()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.status_many() == {
            "staged.txt": ("M", None),
            "unstaged.txt": (None, "M"),
            "untracked.txt": (None, "?"),
        }

    def test_status_many_staged_and_unstaged(self, tmp_path):
        _init_git_repo(tmp_path)
        file = tmp_path / "file.txt"
        file.write_text("original", encoding="utf-8")
        _commit_git_changes(tmp_path)
        file.write_text("staged change", encoding="utf-8")
        subprocess.run(
            ["git", "add", "file.txt"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        file.write_text("unstaged change", encoding="utf-8")
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.status_many() == {"file.txt": ("M", "M")}

    def test_status_many_staged_addition_and_deletion(self, tmp_path):
        _init_git_repo(tmp_path)
        tracked_file = tmp_path / "tracked.txt"
        tracked_file.write_text("original", encoding="utf-8")
        _commit_git_changes(tmp_path)
        added_file = tmp_path / "added.txt"
        added_file.write_text("new file", encoding="utf-8")
        tracked_file.unlink()
        subprocess.run(
            ["git", "add", "-A"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.status_many() == {
            "added.txt": ("A", None),
            "tracked.txt": ("D", None),
        }

    def test_status_many_staged_rename(self, tmp_path):
        _init_git_repo(tmp_path)
        original_file = tmp_path / "original.txt"
        original_file.write_text("content", encoding="utf-8")
        _commit_git_changes(tmp_path)
        renamed_file = tmp_path / "renamed.txt"
        original_file.rename(renamed_file)
        subprocess.run(
            ["git", "add", "-A"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.status_many() == {
            "renamed.txt": ("R", None),
        }

    def test_status_many_unstaged_deletion(self, tmp_path):
        _init_git_repo(tmp_path)
        tracked_file = tmp_path / "tracked.txt"
        tracked_file.write_text("content", encoding="utf-8")
        _commit_git_changes(tmp_path)
        tracked_file.unlink()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.status_many() == {"tracked.txt": (None, "D")}

    def test_status_many_ignored_file(self, tmp_path):
        _init_git_repo(tmp_path)
        (tmp_path / ".gitignore").write_text("*.log\n", encoding="utf-8")
        ignored_file = tmp_path / "debug.log"
        ignored_file.touch()
        git_repo = treex.GitRepository(tmp_path)
        assert git_repo.status_many() == {".gitignore": (None, "?")}


class TestTreeEntries:
    def test_tree_entries_sorted_with_directories_first(self, tmp_path):
        (tmp_path / "zebra.txt").touch()
        (tmp_path / "Alpha.txt").touch()
        (tmp_path / "src").mkdir()
        (tmp_path / "Docs").mkdir()
        (tmp_path / ".git").mkdir()
        entries = treex._get_tree_entries(tmp_path, git_repo=None)
        assert [entry[0].name for entry in entries] == [
            ".git",
            "Docs",
            "src",
            "Alpha.txt",
            "zebra.txt",
        ]

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Not always supported on Windows",
    )
    def test_tree_entries_excludes_symlinks(self, tmp_path):
        target = tmp_path / "target.txt"
        target.touch()
        link = tmp_path / "link.txt"
        link.symlink_to(target)
        entries = treex._get_tree_entries(tmp_path, git_repo=None)
        assert [entry[0].name for entry in entries] == ["target.txt"]


class TestCollectTree:
    def test_collect_tree(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_bytes(b"print('hello')\n")
        (tmp_path / "README.md").write_bytes(b"# README\n")
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, True, False, True)
        assert [row[0] for row in rows] == [
            "├── src",
            "│   └── main.py",
            "└── README.md",
        ]
        assert all(row[0] == row[1] for row in rows)
        assert rows[0][2:] == (None, ("15 B", None, None))
        assert rows[1][3][0] == "15 B"
        assert rows[2][3][0] == "9 B"
        assert stats["directories"] == 1
        assert stats["files"] == 2
        assert stats["total_size"] == (len("print('hello')\n") + len("# README\n"))

    def test_collect_tree_without_metadata(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_bytes(b"print('hello')\n")
        (tmp_path / "README.md").write_bytes(b"# README\n")
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, False, False, True)
        assert rows == [
            ("├── src", "├── src", None, None),
            ("│   └── main.py", "│   └── main.py", "", None),
            ("└── README.md", "└── README.md", "", None),
        ]
        assert stats["directories"] == 1
        assert stats["files"] == 2
        assert stats["total_size"] is None

    def test_collect_tree_colorizes_connectors(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_bytes(b"print('hello')\n")
        (tmp_path / "README.md").write_bytes(b"# README\n")
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, False, False, True)
        colored_rows = []
        treex._render_tree(
            treex._scan_tree(tmp_path, None, False, False, color_enabled=True),
            "",
            colored_rows,
            False,
            True,
            True,
        )
        assert [row[1] for row in colored_rows] == [
            f"{treex.TREE_COLOR}├── {treex.RESET}{treex.DIR_COLOR}src{treex.RESET}",
            f"{treex.TREE_COLOR}│   └── {treex.RESET}main.py",
            f"{treex.TREE_COLOR}└── {treex.RESET}README.md",
        ]

    def test_colorizes_connectors_for_permission_denied(self, tmp_path, capsys):
        with patch("os.scandir", side_effect=PermissionError):
            treex.print_tree(tmp_path, color_enabled=True)
        output = capsys.readouterr().out
        assert f"{treex.TREE_COLOR}└── {treex.RESET}[permission denied]" in output

    def test_collect_tree_without_files(self, tmp_path):
        src = tmp_path / "src"
        nested = src / "nested"
        nested.mkdir(parents=True)
        (src / "main.py").write_bytes(b"12345")
        (nested / "helper.py").write_bytes(b"1234567890")
        (tmp_path / "README.md").write_bytes(b"# README\n")
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, True, False, False)
        assert [row[0] for row in rows] == [
            "└── src",
            "    └── nested",
        ]
        assert all(row[0] == row[1] for row in rows)
        assert rows[0][3] == ("15 B", None, None)
        assert rows[1][3] == ("10 B", None, None)
        assert stats["directories"] == 2
        assert stats["files"] == 3
        assert stats["total_size"] == 24

    def test_collect_tree_without_files_and_without_metadata(self, tmp_path):
        src = tmp_path / "src"
        nested = src / "nested"
        nested.mkdir(parents=True)
        (src / "main.py").write_bytes(b"12345")
        (nested / "helper.py").write_bytes(b"1234567890")
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, False, False, False)
        assert [row[0] for row in rows] == ["└── src", "    └── nested"]
        assert all(
            row[0] == row[1] and row[2] is None and row[3] is None for row in rows
        )
        assert stats["directories"] == 2
        assert stats["files"] == 2
        assert stats["total_size"] is None

    def test_collect_tree_directory_size_includes_nested_files(self, tmp_path):
        src = tmp_path / "src"
        nested = src / "nested"
        nested.mkdir(parents=True)
        (src / "main.py").write_bytes(b"12345")
        (nested / "helper.py").write_bytes(b"1234567890")
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, True, False, True)
        assert rows[0] == ("└── src", "└── src", None, ("15 B", None, None))
        assert rows[1] == (
            "    ├── nested",
            "    ├── nested",
            None,
            ("10 B", None, None),
        )
        assert rows[2][0] == "    │   └── helper.py"
        assert rows[3][0] == "    └── main.py"

    def test_collect_tree_empty_directory_size(self, tmp_path):
        (tmp_path / "empty").mkdir()
        stats = {"directories": 0, "files": 0, "total_size": 0}
        rows = []
        treex._collect_tree(tmp_path, "", stats, None, rows, True, False, True)
        assert rows == [("└── empty", "└── empty", None, ("0 B", None, None))]
        assert stats["directories"] == 1
        assert stats["files"] == 0
        assert stats["total_size"] == 0

    def test_collect_tree_permission_denied(self, tmp_path):
        rows = []
        stats = {"directories": 0, "files": 0, "total_size": 0}
        with patch("os.scandir", side_effect=PermissionError):
            treex._collect_tree(tmp_path, "", stats, None, rows, True, False, True)
        assert rows == [
            ("└── [permission denied]", "└── [permission denied]", None, None)
        ]
        assert stats["directories"] == 0
        assert stats["files"] == 0
        assert stats["total_size"] == 0

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Executable permission bits are not reliably supported on Windows",
    )
    def test_collect_tree_colorizes_executables(self, tmp_path):
        executable = tmp_path / "script.sh"
        executable.touch()
        executable.chmod(0o755)
        rows = []
        treex._collect_tree(
            tmp_path,
            "",
            {"total_size": 0, "files": 0, "directories": 0},
            None,
            rows,
            True,
            False,
            True,
            color_enabled=True,
        )
        assert len(rows) == 1
        assert rows[0][0].endswith("script.sh")
        assert rows[0][1].endswith(f"{treex.EXE_COLOR}script.sh{treex.RESET}")


class TestScanTree:
    def test_include_matches_relative_path(self, tmp_path):
        src = tmp_path / "src"
        tests = tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "app.py").touch()
        (tests / "app.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="src/*.py",
        )
        assert [node["name"] for node in nodes] == ["src"]
        assert [node["name"] for node in nodes[0]["children"]] == ["app.py"]
        assert nodes[0]["contains_match"] is True

    def test_exclude_matches_relative_path(self, tmp_path):
        (tmp_path / "app.py").touch()
        (tmp_path / "test_app.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            exclude_pattern="test_*.py",
        )
        assert [node["name"] for node in nodes] == ["app.py"]

    def test_include_matches_nested_relative_paths(self, tmp_path):
        nested = tmp_path / "src" / "nested"
        nested.mkdir(parents=True)
        (tmp_path / "src" / "app.py").touch()
        (nested / "helper.py").touch()
        (tmp_path / "other.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="src/*.py",
        )
        assert [node["name"] for node in nodes] == ["src"]
        assert [node["name"] for node in nodes[0]["children"]] == ["nested", "app.py"]
        assert [node["name"] for node in nodes[0]["children"][0]["children"]] == [
            "helper.py"
        ]
        assert nodes[0]["children"][1]["contains_match"] is True

    def test_exclude_overrides_include(self, tmp_path):
        (tmp_path / "app.py").touch()
        (tmp_path / "test_app.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="*.py",
            exclude_pattern="test_*.py",
        )
        assert [node["name"] for node in nodes] == ["app.py"]

    def test_include_hides_directories_without_matches(self, tmp_path):
        matching = tmp_path / "matching"
        matching.mkdir()
        (matching / "app.py").touch()
        nonmatching = tmp_path / "nonmatching"
        nonmatching.mkdir()
        (nonmatching / "notes.txt").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="*.py",
        )
        assert [node["name"] for node in nodes] == ["matching"]
        assert nodes[0]["contains_match"] is True

    def test_include_regex_matches_relative_path(self, tmp_path):
        src = tmp_path / "src"
        tests = tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "app.py").touch()
        (tests / "app.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_regex=re.compile(r"^src/.*\.py$"),
        )
        assert [node["name"] for node in nodes] == ["src"]
        assert [node["name"] for node in nodes[0]["children"]] == ["app.py"]
        assert nodes[0]["contains_match"] is True

    def test_exclude_regex_matches_relative_path(self, tmp_path):
        nested = tmp_path / "src" / "tests"
        nested.mkdir(parents=True)
        (tmp_path / "app.py").touch()
        (nested / "test_app.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            exclude_regex=re.compile(r"(^|/)tests/"),
        )
        assert [node["name"] for node in nodes] == ["src", "app.py"]
        assert [node["name"] for node in nodes[0]["children"]] == ["tests"]
        assert nodes[0]["children"][0]["children"] == []

    def test_exclude_regex_overrides_include(self, tmp_path):
        (tmp_path / "app.py").touch()
        (tmp_path / "test_app.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="*.py",
            exclude_regex=re.compile(r"(^|/)test_"),
        )
        assert [node["name"] for node in nodes] == ["app.py"]

    def test_glob_and_regex_include_filters(self, tmp_path):
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").touch()
        (src / "app.txt").touch()
        (tmp_path / "other.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="src/*",
            include_regex=re.compile(r"\.py$"),
        )
        assert [node["name"] for node in nodes] == ["src"]
        assert [node["name"] for node in nodes[0]["children"]] == ["app.py"]

    def test_max_depth_limits_recursion(self, tmp_path):
        nested = tmp_path / "one" / "two"
        nested.mkdir(parents=True)
        (nested / "file.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            max_depth=2,
        )
        assert [node["name"] for node in nodes] == ["one"]
        assert [node["name"] for node in nodes[0]["children"]] == ["two"]
        assert nodes[0]["children"][0]["children"] == []

    def test_max_depth_with_include_filter(self, tmp_path):
        nested = tmp_path / "one" / "two"
        nested.mkdir(parents=True)
        (nested / "file.py").touch()
        nodes = treex._scan_tree(
            tmp_path,
            None,
            False,
            False,
            include_pattern="*.py",
            max_depth=2,
        )
        assert nodes == []

    def test_relative_prefix_matches_nested_paths(self, tmp_path):
        nested = tmp_path / "nested"
        nested.mkdir()
        (nested / "app.py").touch()
        (nested / "notes.txt").touch()
        nodes = treex._scan_tree(
            nested,
            None,
            False,
            False,
            include_pattern="src/*.py",
            relative_prefix="src",
        )
        assert [node["name"] for node in nodes] == ["app.py"]
        assert nodes[0]["contains_match"] is True


class TestPrintTreeStatistics:
    def test_counts_files_and_directories(self, tmp_path):
        (tmp_path / "dir").mkdir()
        (tmp_path / "file.txt").write_bytes(b"hello")
        stats = treex.print_tree(tmp_path, show_tree=False)
        assert stats["directories"] == 1
        assert stats["files"] == 1
        assert stats["total_size"] == 5

    def test_filtered_statistics_without_tree(self, tmp_path, capsys):
        (tmp_path / "main.py").write_bytes(b"12345")
        (tmp_path / "notes.txt").write_bytes(b"1234567")
        stats = treex.print_tree(tmp_path, show_tree=False, include_pattern="*.py")
        assert capsys.readouterr().out == ""
        assert stats["files"] == 1
        assert stats["total_size"] == 5

    def test_filtered_statistics_without_files(self, tmp_path, capsys):
        directory = tmp_path / "src"
        directory.mkdir()
        (directory / "main.py").write_bytes(b"12345")
        (directory / "notes.txt").write_bytes(b"1234567890")
        stats = treex.print_tree(tmp_path, show_files=False, include_pattern="*.py")
        output = capsys.readouterr().out
        assert "src" in output
        assert "main.py" not in output
        assert "notes.txt" not in output
        assert stats["directories"] == 1
        assert stats["files"] == 1
        assert stats["total_size"] == 5

    def test_total_size_is_none_without_metadata(self, tmp_path):
        (tmp_path / "main.py").write_bytes(b"12345")
        (tmp_path / "notes.txt").write_bytes(b"1234567890")
        stats = treex.print_tree(tmp_path, show_metadata=False, include_pattern="*.py")
        assert stats["files"] == 1
        assert stats["total_size"] is None

    def test_counts_only_matching_files(self, tmp_path):
        (tmp_path / "one.py").write_bytes(b"123")
        (tmp_path / "two.py").write_bytes(b"12345")
        (tmp_path / "notes.txt").write_bytes(b"1234567")
        stats = treex.print_tree(tmp_path, show_tree=False, include_pattern="*.py")
        assert stats["files"] == 2
        assert stats["total_size"] == 8

    def test_counts_nested_directories(self, tmp_path):
        nested = tmp_path / "one" / "two"
        nested.mkdir(parents=True)
        (nested / "file.txt").write_bytes(b"hello")
        stats = treex.print_tree(tmp_path, show_tree=False)
        assert stats["directories"] == 2
        assert stats["files"] == 1
        assert stats["total_size"] == 5

    def test_counts_files_hidden_from_output(self, tmp_path):
        nested = tmp_path / "one" / "two"
        nested.mkdir(parents=True)
        (nested / "file.txt").write_bytes(b"hello")
        stats = treex.print_tree(tmp_path, show_tree=False, show_files=False)
        assert stats["directories"] == 2
        assert stats["files"] == 1
        assert stats["total_size"] == 5

    def test_counts_files_matching_relative_path(self, tmp_path):
        src = tmp_path / "src"
        tests = tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "app.py").write_bytes(b"hello")
        (tests / "app.py").write_bytes(b"world")
        stats = treex.print_tree(
            tmp_path,
            show_tree=False,
            include_pattern="src/*.py",
        )
        assert stats["files"] == 1
        assert stats["total_size"] == 5

    def test_unmatched_regex_returns_zero_statistics(self, tmp_path):
        (tmp_path / "app.py").write_bytes(b"hello")
        stats = treex.print_tree(
            tmp_path,
            show_tree=False,
            include_regex=re.compile(r"\.PY$"),
        )
        assert stats["files"] == 0
        assert stats["total_size"] == 0

    def test_combined_filters_respect_max_depth(self, tmp_path):
        (tmp_path / "main.py").write_bytes(b"123")
        (tmp_path / "test_main.py").write_bytes(b"12345")
        nested = tmp_path / "src"
        nested.mkdir()
        (nested / "helper.py").write_bytes(b"1234567")
        deeper = nested / "deeper"
        deeper.mkdir()
        (deeper / "deep.py").write_bytes(b"123456789")
        stats = treex.print_tree(
            tmp_path,
            show_tree=False,
            include_pattern="*.py",
            exclude_pattern="test_*.py",
            max_depth=2,
        )
        assert stats["files"] == 2
        assert stats["total_size"] == 10


class TestPrintTree:
    def test_prints_files_and_directories(self, tmp_path, capsys):
        (tmp_path / "dir").mkdir()
        (tmp_path / "file.txt").write_bytes(b"hello")
        treex.print_tree(tmp_path)
        output = capsys.readouterr().out
        assert "dir" in output
        assert "file.txt" in output

    def test_suppresses_tree_when_disabled(self, tmp_path, capsys):
        (tmp_path / "file.txt").write_bytes(b"hello")
        treex.print_tree(tmp_path, show_tree=False)
        assert capsys.readouterr().out == ""

    def test_suppresses_metadata_when_disabled(self, tmp_path, capsys):
        (tmp_path / "file.txt").write_bytes(b"hello")
        treex.print_tree(tmp_path, show_metadata=False)
        output = capsys.readouterr().out
        assert output.strip().endswith("file.txt")
        assert "5 B" not in output

    def test_hides_files_but_keeps_directories(self, tmp_path, capsys):
        nested = tmp_path / "one" / "two"
        nested.mkdir(parents=True)
        (nested / "file.txt").write_bytes(b"hello")
        treex.print_tree(tmp_path, show_files=False)
        output = capsys.readouterr().out
        assert "└── one" in output
        assert "    └── two" in output
        assert "file.txt" not in output

    def test_hides_files_and_metadata(self, tmp_path, capsys):
        nested = tmp_path / "one" / "two"
        nested.mkdir(parents=True)
        (nested / "file.txt").write_bytes(b"hello")
        treex.print_tree(tmp_path, show_metadata=False, show_files=False)
        output = capsys.readouterr().out
        assert "└── one" in output
        assert "    └── two" in output
        assert "file.txt" not in output
        assert "5 B" not in output

    def test_include_glob_matches_relative_path(self, tmp_path, capsys):
        src = tmp_path / "src"
        tests = tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "app.py").write_bytes(b"hello")
        (tests / "app.py").write_bytes(b"world")
        treex.print_tree(tmp_path, include_pattern="src/*.py")
        output = capsys.readouterr().out
        assert "src" in output
        assert "tests" not in output
        assert "app.py" in output

    def test_include_glob_matches_nested_files(self, tmp_path, capsys):
        (tmp_path / "main.py").touch()
        (tmp_path / "README.md").touch()
        nested = tmp_path / "src"
        nested.mkdir()
        (nested / "helper.py").touch()
        (nested / "config.json").touch()
        treex.print_tree(tmp_path, include_pattern="*.py")
        output = capsys.readouterr().out
        assert "main.py" in output
        assert "helper.py" in output
        assert "README.md" not in output
        assert "config.json" not in output
        assert "src" in output

    def test_include_glob_is_case_sensitive(self, tmp_path, capsys):
        (tmp_path / "lower.py").touch()
        (tmp_path / "upper.PY").touch()
        treex.print_tree(tmp_path, include_pattern="*.py")
        output = capsys.readouterr().out
        assert "lower.py" in output
        assert "upper.PY" not in output

    def test_exclude_glob_is_case_sensitive(self, tmp_path, capsys):
        (tmp_path / "lower.py").touch()
        (tmp_path / "upper.PY").touch()
        treex.print_tree(tmp_path, exclude_pattern="*.py")
        output = capsys.readouterr().out
        assert "lower.py" not in output
        assert "upper.PY" in output

    def test_exclude_glob_overrides_include_glob(self, tmp_path, capsys):
        (tmp_path / "app.py").write_bytes(b"hello")
        (tmp_path / "test_app.py").write_bytes(b"world")
        treex.print_tree(
            tmp_path,
            include_pattern="*.py",
            exclude_pattern="test_*.py",
        )
        output = capsys.readouterr().out
        assert "app.py" in output
        assert "test_app.py" not in output

    def test_hides_directories_without_matching_files(self, tmp_path, capsys):
        matching = tmp_path / "matching"
        matching.mkdir()
        (matching / "main.py").touch()
        nonmatching = tmp_path / "nonmatching"
        nonmatching.mkdir()
        (nonmatching / "notes.txt").touch()
        treex.print_tree(tmp_path, include_pattern="*.py")
        output = capsys.readouterr().out
        assert "matching" in output
        assert "main.py" in output
        assert "nonmatching" not in output
        assert "notes.txt" not in output

    def test_include_regex_matches_relative_path(self, tmp_path, capsys):
        src = tmp_path / "src"
        tests = tmp_path / "tests"
        src.mkdir()
        tests.mkdir()
        (src / "app.py").write_bytes(b"hello")
        (tests / "app.py").write_bytes(b"world")
        treex.print_tree(tmp_path, include_regex=re.compile(r"^src/.*\.py$"))
        output = capsys.readouterr().out
        assert "src" in output
        assert "tests" not in output
        assert "app.py" in output

    def test_exclude_regex_matches_relative_path(self, tmp_path, capsys):
        nested = tmp_path / "src" / "tests"
        nested.mkdir(parents=True)
        (tmp_path / "app.py").write_bytes(b"hello")
        (nested / "test_app.py").write_bytes(b"world")
        treex.print_tree(tmp_path, exclude_regex=re.compile(r"(^|/)tests/"))
        output = capsys.readouterr().out
        assert "app.py" in output
        assert "test_app.py" not in output

    def test_include_regex_is_case_sensitive(self, tmp_path, capsys):
        (tmp_path / "app.py").write_bytes(b"hello")
        treex.print_tree(tmp_path, include_regex=re.compile(r"\.PY$"))
        assert "app.py" not in capsys.readouterr().out

    def test_exclude_regex_is_case_sensitive(self, tmp_path, capsys):
        (tmp_path / "lower.py").write_bytes(b"hello")
        (tmp_path / "upper.PY").write_bytes(b"world")
        treex.print_tree(tmp_path, exclude_regex=re.compile(r"\.py$"))
        output = capsys.readouterr().out
        assert "lower.py" not in output
        assert "upper.PY" in output

    def test_exclude_regex_overrides_include_glob(self, tmp_path, capsys):
        (tmp_path / "app.py").write_bytes(b"hello")
        (tmp_path / "test_app.py").write_bytes(b"world")
        treex.print_tree(
            tmp_path,
            include_pattern="*.py",
            exclude_regex=re.compile(r"(^|/)test_"),
        )
        output = capsys.readouterr().out
        assert "app.py" in output
        assert "test_app.py" not in output

    def test_exclude_glob_overrides_include_regex(self, tmp_path, capsys):
        (tmp_path / "app.py").write_bytes(b"hello")
        (tmp_path / "test_app.py").write_bytes(b"world")
        treex.print_tree(
            tmp_path,
            include_regex=re.compile(r"\.py$"),
            exclude_pattern="test_*.py",
        )
        output = capsys.readouterr().out
        assert "app.py" in output
        assert "test_app.py" not in output

    def test_include_glob_and_regex_must_both_match(self, tmp_path, capsys):
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").write_bytes(b"hello")
        (src / "app.txt").write_bytes(b"world")
        (tmp_path / "other.py").write_bytes(b"!")
        treex.print_tree(
            tmp_path,
            include_pattern="src/*",
            include_regex=re.compile(r"\.py$"),
        )
        output = capsys.readouterr().out
        assert "app.py" in output
        assert "app.txt" not in output
        assert "other.py" not in output

    def test_directory_size_is_recursive(self, tmp_path, capsys):
        directory = tmp_path / "dir"
        nested = directory / "nested"
        nested.mkdir(parents=True)
        (directory / "one.txt").write_bytes(b"12345")
        (nested / "two.txt").write_bytes(b"1234567890")
        treex.print_tree(tmp_path)
        output = capsys.readouterr().out
        directory_line = next(line for line in output.splitlines() if "dir" in line)
        nested_line = next(line for line in output.splitlines() if "nested" in line)
        assert "15 B" in directory_line
        assert "10 B" in nested_line

    def test_directory_size_with_hidden_files(self, tmp_path, capsys):
        directory = tmp_path / "dir"
        nested = directory / "nested"
        nested.mkdir(parents=True)
        (directory / "one.txt").write_bytes(b"12345")
        (nested / "two.txt").write_bytes(b"1234567890")
        treex.print_tree(tmp_path, show_files=False)
        output = capsys.readouterr().out
        directory_line = next(line for line in output.splitlines() if "dir" in line)
        nested_line = next(line for line in output.splitlines() if "nested" in line)
        assert "one.txt" not in output
        assert "two.txt" not in output
        assert "15 B" in directory_line
        assert "10 B" in nested_line

    def test_empty_directory_has_zero_size(self, tmp_path, capsys):
        (tmp_path / "empty").mkdir()
        treex.print_tree(tmp_path)
        output = capsys.readouterr().out
        empty_line = next(line for line in output.splitlines() if "empty" in line)
        assert "0 B" in empty_line

    def test_directory_size_excludes_gitignored_files(self, tmp_path, capsys):
        _init_git_repo(tmp_path)
        directory = tmp_path / "data"
        directory.mkdir()
        (directory / "included.txt").write_bytes(b"12345")
        (directory / "ignored.txt").write_bytes(b"1234567890")
        (tmp_path / ".gitignore").write_text("data/ignored.txt\n", encoding="utf-8")
        git_repo = treex.GitRepository(tmp_path)
        treex.print_tree(tmp_path, git_repo=git_repo)
        output = capsys.readouterr().out
        data_line = next(line for line in output.splitlines() if "data" in line)
        assert "5 B" in data_line
        assert "15 B" not in data_line
        assert "ignored.txt" not in output

    def test_reports_permission_denied(self, tmp_path, capsys):
        directory = tmp_path / "restricted"
        directory.mkdir()
        with patch("os.scandir", side_effect=PermissionError):
            treex.print_tree(directory)
        assert "[permission denied]" in capsys.readouterr().out

    def test_aligns_directory_and_file_metadata(self, tmp_path, capsys):
        directory = tmp_path / "dir"
        directory.mkdir()
        (directory / "file.txt").write_bytes(b"hello")
        (tmp_path / "long_filename.txt").write_bytes(b"hello")
        treex.print_tree(tmp_path)
        lines = capsys.readouterr().out.splitlines()
        size_positions = [
            line.index("5 B") for line in lines if "dir" in line or ".txt" in line
        ]
        assert len(size_positions) == 3
        assert len(set(size_positions)) == 1

    def test_colorizes_directories(self, tmp_path, capsys):
        directory = tmp_path / "src"
        directory.mkdir()
        regular_file = tmp_path / "file.txt"
        regular_file.touch()
        treex.print_tree(tmp_path, color_enabled=True)
        output = capsys.readouterr().out
        assert f"{treex.DIR_COLOR}src{treex.RESET}" in output
        assert "file.txt" in output
        assert f"{treex.EXE_COLOR}file.txt{treex.RESET}" not in output

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Requires POSIX executable permissions",
    )
    def test_colorizes_executables(self, tmp_path, capsys):
        executable = tmp_path / "script.sh"
        executable.touch()
        executable.chmod(0o755)
        treex.print_tree(tmp_path, color_enabled=True)
        output = capsys.readouterr().out
        assert f"{treex.EXE_COLOR}script.sh{treex.RESET}" in output

    def test_colorizes_git_status_markers(self, tmp_path, capsys):
        _init_git_repo(tmp_path)
        for name in ("staged.txt", "unstaged.txt", "both.txt"):
            (tmp_path / name).write_text("original", encoding="utf-8")
        _commit_git_changes(tmp_path)
        (tmp_path / "staged.txt").write_text("staged", encoding="utf-8")
        (tmp_path / "both.txt").write_text("staged", encoding="utf-8")
        subprocess.run(
            ["git", "add", "staged.txt", "both.txt"],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )
        (tmp_path / "unstaged.txt").write_text("unstaged", encoding="utf-8")
        (tmp_path / "both.txt").write_text("unstaged", encoding="utf-8")
        (tmp_path / "untracked.txt").write_text("new", encoding="utf-8")
        git_repo = treex.GitRepository(tmp_path)
        treex.print_tree(
            tmp_path,
            git_repo=git_repo,
            show_metadata=False,
            color_enabled=True,
        )
        lines = capsys.readouterr().out.splitlines()
        assert any(
            "staged.txt" in line
            and f"{treex.GIT_STATUS_COLORS['M']}M{treex.RESET}" in line
            for line in lines
        )
        assert any(
            "unstaged.txt" in line
            and f"{treex.GIT_STATUS_COLORS['M']}M{treex.RESET}" in line
            for line in lines
        )
        assert any(
            "both.txt" in line
            and f"{treex.GIT_STATUS_COLORS['M']}MM{treex.RESET}" in line
            for line in lines
        )
        assert any(
            "untracked.txt" in line
            and f"{treex.GIT_STATUS_COLORS['?']}?{treex.RESET}" in line
            for line in lines
        )

    def test_aligns_metadata_without_color_with_git_status(self, tmp_path, capsys):
        _init_git_repo(tmp_path)
        (tmp_path / "file.txt").write_text("original", encoding="utf-8")
        _commit_git_changes(tmp_path)
        (tmp_path / "file.txt").write_text("modified", encoding="utf-8")
        (tmp_path / "long_filename.txt").write_text("new", encoding="utf-8")

        git_repo = treex.GitRepository(tmp_path)
        treex.print_tree(
            tmp_path,
            git_repo=git_repo,
            color_enabled=False,
        )
        lines = capsys.readouterr().out.splitlines()
        size_positions = [line.index("B") for line in lines if ".txt" in line]
        assert len(size_positions) == 2
        assert len(set(size_positions)) == 1


class TestPrintSummary:
    def test_print_summary(self, capsys):
        stats = {
            "directories": 1234,
            "files": 5678,
            "total_size": 1234567,
        }
        treex.print_summary(stats)
        output = capsys.readouterr().out
        assert output == "1,234 directories • 5,678 files • 1.2 MB\n"

    def test_print_summary_small_values(self, capsys):
        stats = {
            "directories": 2,
            "files": 15,
            "total_size": 500,
        }
        treex.print_summary(stats)
        output = capsys.readouterr().out
        assert output == "2 directories • 15 files • 500 B\n"

    def test_print_summary_singular(self, capsys):
        stats = {
            "directories": 1,
            "files": 1,
            "total_size": 5,
        }
        treex.print_summary(stats)
        output = capsys.readouterr().out
        assert output == "1 directory • 1 file • 5 B\n"

    def test_print_summary_with_metadata_suppressed(self, capsys):
        stats = {
            "directories": 1234,
            "files": 5678,
            "total_size": None,
        }
        treex.print_summary(stats)
        output = capsys.readouterr().out
        assert output == "1,234 directories • 5,678 files\n"


class TestPositiveInt:
    def test_valid_positive_integer(self):
        assert treex._positive_int(1) == 1

    @pytest.mark.parametrize("value", ["0", "-1"])
    def test_rejects_zero_and_negative_integers(self, value):
        with pytest.raises(
            treex.argparse.ArgumentTypeError,
            match="must be at least 1",
        ):
            treex._positive_int(value)

    @pytest.mark.parametrize("value", ["abc", "1.5", ""])
    def test_rejects_non_integer_input(self, value):
        with pytest.raises(
            treex.argparse.ArgumentTypeError,
            match="must be a positive integer",
        ):
            treex._positive_int(value)


class TestArgumentParsing:
    def test_defaults(self):
        args = treex.parse_args([])
        assert args.directory == Path()
        assert args.all is False
        assert args.modified is False
        assert args.quiet is False
        assert args.dirs is False
        assert args.summary is False
        assert args.include is None
        assert args.exclude is None
        assert args.include_regex is None
        assert args.exclude_regex is None
        assert args.depth is None
        assert args.color == "auto"

    def test_directory(self):
        args = treex.parse_args(["/tmp/project"])
        assert args.directory == Path("/tmp/project")

    @pytest.mark.parametrize("option", ["-h", "--help"])
    def test_custom_usage_in_help(self, option, capsys):
        with pytest.raises(SystemExit) as exc_info:
            treex.parse_args([option])
        assert exc_info.value.code == 0
        output = capsys.readouterr().out
        assert output.splitlines()[0] == f"usage: {treex.PROG} [OPTIONS] [directory]"

    @pytest.mark.parametrize("option", ["-V", "--version"])
    def test_version(self, option, capsys):
        with pytest.raises(SystemExit) as exc_info:
            treex.parse_args([option])
        assert exc_info.value.code == 0
        output = capsys.readouterr().out
        assert output.strip() == f"{treex.PROG} {treex.__version__}"

    @pytest.mark.parametrize("option", ["-a", "--all"])
    def test_all(self, option):
        args = treex.parse_args([option])
        assert args.all is True

    @pytest.mark.parametrize("option", ["-m", "--modified"])
    def test_modified(self, option):
        args = treex.parse_args([option])
        assert args.modified is True

    @pytest.mark.parametrize("option", ["-q", "--quiet"])
    def test_quiet(self, option):
        args = treex.parse_args([option])
        assert args.quiet is True

    @pytest.mark.parametrize("option", ["-d", "--dirs"])
    def test_dirs(self, option):
        args = treex.parse_args([option])
        assert args.dirs is True

    @pytest.mark.parametrize("option", ["-s", "--summary"])
    def test_summary(self, option):
        args = treex.parse_args([option])
        assert args.summary is True

    @pytest.mark.parametrize("option", ["-i", "--include"])
    def test_include(self, option):
        args = treex.parse_args([option, "*.py"])
        assert args.include == "*.py"

    @pytest.mark.parametrize("option", ["-e", "--exclude"])
    def test_exclude(self, option):
        args = treex.parse_args([option, "*.pyc"])
        assert args.exclude == "*.pyc"

    @pytest.mark.parametrize("option", ["-I", "--include-regex"])
    def test_include_regex(self, option):
        args = treex.parse_args([option, r"\.py$"])
        assert args.include_regex == r"\.py$"

    @pytest.mark.parametrize("option", ["-E", "--exclude-regex"])
    def test_exclude_regex(self, option):
        args = treex.parse_args([option, r"test_"])
        assert args.exclude_regex == r"test_"

    @pytest.mark.parametrize("option", ["-D", "--depth"])
    def test_depth(self, option):
        args = treex.parse_args([option, "3"])
        assert args.depth == 3

    @pytest.mark.parametrize("option", ["-D", "--depth"])
    @pytest.mark.parametrize("depth", ["0", "-1"])
    def test_depth_must_be_positive(self, option, depth, capsys):
        with pytest.raises(SystemExit) as exc_info:
            treex.parse_args([option, depth])
        assert exc_info.value.code == 2
        assert "must be at least 1" in capsys.readouterr().err

    @pytest.mark.parametrize("option", ["-D", "--depth"])
    def test_depth_must_be_integer(self, option, capsys):
        with pytest.raises(SystemExit) as exc_info:
            treex.parse_args([option, "abc"])
        assert exc_info.value.code == 2
        assert "must be a positive integer" in capsys.readouterr().err

    @pytest.mark.parametrize("option", ["-c", "--color"])
    @pytest.mark.parametrize("color", ["auto", "always", "never"])
    def test_color(self, option, color):
        args = treex.parse_args([option, color])
        assert args.color == color

    @pytest.mark.parametrize("option", ["-c", "--color"])
    def test_invalid_color(self, option, capsys):
        with pytest.raises(SystemExit) as exc_info:
            treex.parse_args([option, "invalid"])
        assert exc_info.value.code == 2
        assert "invalid choice" in capsys.readouterr().err

    def test_all_short_options_combined(self):
        args = treex.parse_args(
            [
                "-a",
                "-m",
                "-q",
                "-d",
                "-s",
                "-i",
                "*.py",
                "-e",
                "test_*.py",
                "-I",
                r"^src/",
                "-E",
                r"(^|/)generated/",
                "-D",
                "3",
                "-c",
                "always",
                "/tmp/project",
            ]
        )
        assert args.all is True
        assert args.modified is True
        assert args.quiet is True
        assert args.dirs is True
        assert args.summary is True
        assert args.include == "*.py"
        assert args.exclude == "test_*.py"
        assert args.include_regex == r"^src/"
        assert args.exclude_regex == r"(^|/)generated/"
        assert args.depth == 3
        assert args.color == "always"
        assert args.directory == Path("/tmp/project")

    def test_all_long_options_combined(self):
        args = treex.parse_args(
            [
                "--all",
                "--modified",
                "--quiet",
                "--dirs",
                "--summary",
                "--include",
                "*.py",
                "--exclude",
                "test_*.py",
                "--include-regex",
                r"^src/",
                "--exclude-regex",
                r"(^|/)generated/",
                "--depth",
                "3",
                "--color",
                "never",
                "/tmp/project",
            ]
        )
        assert args.all is True
        assert args.modified is True
        assert args.quiet is True
        assert args.dirs is True
        assert args.summary is True
        assert args.include == "*.py"
        assert args.exclude == "test_*.py"
        assert args.include_regex == r"^src/"
        assert args.exclude_regex == r"(^|/)generated/"
        assert args.depth == 3
        assert args.color == "never"
        assert args.directory == Path("/tmp/project")


class TestMain:
    def test_success(self, tmp_path, capsys):
        (tmp_path / "file.txt").write_text("hello", encoding="utf-8")
        with patch.object(sys, "argv", [treex.PROG, str(tmp_path)]):
            assert treex.main() == 0
        output = capsys.readouterr().out
        assert str(tmp_path) in output
        assert "file.txt" in output
        assert "5 B" in output
        assert "1 file" in output

    def test_dirs(self, tmp_path, capsys):
        directory = tmp_path / "dir"
        directory.mkdir()
        (tmp_path / "file.txt").write_text("hello", encoding="utf-8")
        with patch.object(sys, "argv", [treex.PROG, "--dirs", str(tmp_path)]):
            assert treex.main() == 0
        output = capsys.readouterr().out
        assert str(tmp_path) in output
        assert "dir" in output
        assert "file.txt" not in output
        assert "1 directory" in output
        assert "1 file" in output

    @pytest.mark.parametrize(
        ("color_option", "is_tty", "environment", "expected"),
        [
            ("auto", True, {}, True),
            ("auto", False, {}, False),
            ("auto", True, {"NO_COLOR": ""}, False),
            ("always", False, {"NO_COLOR": ""}, True),
            ("never", True, {}, False),
        ],
    )
    def test_color_resolution(
        self, tmp_path, color_option, is_tty, environment, expected
    ):
        with (
            patch.object(
                sys, "argv", [treex.PROG, "--color", color_option, str(tmp_path)]
            ),
            patch.object(sys.stdout, "isatty", return_value=is_tty),
            patch.object(treex.os, "environ", environment),
            patch.object(treex, "print_tree", return_value={}) as print_tree,
            patch.object(treex, "print_summary"),
        ):
            assert treex.main() == 0
        assert print_tree.call_args.kwargs["color_enabled"] is expected
