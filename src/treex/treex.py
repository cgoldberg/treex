# Copyright (c) 2026-2027 Corey Goldberg
# SPDX-License-Identifier: MIT


"""List directory contents as a tree with file and directory metadata.

The directory tree is rendered using Unicode box-drawing characters, with
optional colored output to distinguish directories, executable files, and
Git status indicators.

When run inside a Git repository, files and directories ignored by Git are
automatically excluded using applicable `.gitignore` rules. Git status
indicators reflect staged and unstaged changes to repository files. Git
integration is handled natively by Gitoxide (`gix`) and does not require
Git to be installed. If the directory is not part of a Git repository,
the filesystem is scanned normally without Git filtering or status
indicators.
"""

import argparse
import fnmatch
import os
import re
import sys
from contextlib import suppress
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from ._native import NativeGitRepository

try:
    __version__ = version("treex-cli")
except PackageNotFoundError:
    __version__ = "unknown"


PROG = "treex"
RESET = "\033[0m"
DIR_COLOR = "\033[1;38;2;115;175;255m"
EXE_COLOR = "\033[38;2;120;220;140m"
TREE_COLOR = "\033[38;2;100;100;100m"
GIT_STATUS_COLORS = {
    "?": "\033[38;2;120;220;140m",
    "A": "\033[38;2;120;220;140m",
    "M": "\033[1;38;2;115;175;255m",
    "R": "\033[38;2;235;190;90m",
    "U": "\033[38;2;255;100;100m",
}


def _colorize(name, kind, is_exe, enabled):
    """Apply filesystem colors to an entry name."""
    if not enabled:
        return name
    if kind == "directory":
        color = DIR_COLOR
    elif is_exe:
        color = EXE_COLOR
    else:
        return name
    return f"{color}{name}{RESET}"


class GitRepository:
    """Access Git repository information and ignore rules using Gitoxide."""

    def __init__(self, directory):
        self.directory = Path(directory).resolve()
        self.enabled = False
        self.repo_root = None
        self._native = None
        # Discover the repository and initialize Gitoxide
        try:
            self._native = NativeGitRepository(str(self.directory))
        except RuntimeError:
            return
        if self._native.repo_root is None:
            self._native = None
            return
        # Enable Git support if this is a repository
        self.repo_root = Path(self._native.repo_root).resolve()
        self.enabled = True

    def ignored(self, path):
        """Check whether a path is ignored by Git."""
        return bool(self.ignored_many([path]))

    def ignored_many(self, paths, directory_flags=None):
        """Return the paths ignored by Git."""
        if not self.enabled or self.repo_root is None or self._native is None:
            return set()
        candidates = []
        relative_paths = []
        for path in paths:
            try:
                relative = path.relative_to(self.repo_root)
            except (ValueError, OSError):
                continue
            candidates.append(path)
            is_dir = (
                directory_flags[path]
                if directory_flags is not None and path in directory_flags
                else path.is_dir()
            )
            relative_paths.append((os.fsencode(relative.as_posix()), is_dir))
        if not relative_paths:
            return set()
        results = self._native.ignored_many(relative_paths)
        return {
            path for path, ignored in zip(candidates, results, strict=True) if ignored
        }

    def status_many(self):
        """Return Git status information for changed repository paths."""
        if not self.enabled or self._native is None:
            return {}
        return {
            os.fsdecode(path): (staged, unstaged)
            for path, staged, unstaged in self._native.status_many()
        }


def _format_size(size):
    """Format bytes as a human-readable size."""
    units = ["B", "KB", "MB", "GB", "TB"]
    for unit in units:
        if size < 1024:
            if unit == "B":
                return f"{size} B"
            return f"{size:.1f} {unit}"
        size /= 1024
    # Anything above 1 TB is shown in TB
    return f"{size:.1f} TB"


def _format_modified(timestamp):
    """Format a modification timestamp."""
    return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M")


def _is_binary_file(path, chunk_size=8192):
    """Check if the file appears to be binary."""
    try:
        with path.open("rb") as f:
            chunk = f.read(chunk_size)
        if not chunk:
            return False
        # Check for NUL bytes
        if b"\x00" in chunk:
            return True
        # Treat files that aren't valid UTF-8 as binary
        try:
            chunk.decode("utf-8")
        except UnicodeDecodeError:
            return True
        else:
            return False
    except OSError:
        return True


def _count_lines(path):
    """Count lines without loading the entire file into memory."""
    try:
        with path.open("rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return None


def _file_metadata(path, show_modified=True, stat_result=None):
    """Collect file metadata, identifying binary files and counting text lines.

    Reuses a previously collected stat result when available. Reads files in
    chunks to avoid loading large files into memory. Checks the initial bytes
    for NUL characters and invalid UTF-8 to identify binary files, and counts
    lines for text files in a single pass. Empty files are handled without
    opening them. Returns formatted size, line count or file status, byte
    size, and modification time.
    """
    try:
        stat = stat_result if stat_result is not None else path.stat()
        size = stat.st_size
        modified = _format_modified(stat.st_mtime) if show_modified else None
    except OSError:
        return "?", "[unreadable]", 0, None
    size_text = _format_size(size)
    if size == 0:
        return size_text, "0 lines", size, modified
    try:
        f = path.open("rb")
    except OSError:
        return size_text, "[binary]", size, modified
    with f:
        try:
            chunk = f.read(8192)
        except OSError:
            return size_text, "[binary]", size, modified
        if chunk:
            if b"\x00" in chunk:
                return size_text, "[binary]", size, modified
            try:
                chunk.decode("utf-8")
            except UnicodeDecodeError:
                return size_text, "[binary]", size, modified
        lines = chunk.count(b"\n")
        last_byte = chunk[-1:] if chunk else b""
        # A short read from a regular file normally means EOF.
        if len(chunk) == 8192:
            try:
                while True:
                    # Use a larger chunk size (256 KB) to reduce read-call
                    # overhead when counting lines in large files.
                    chunk = f.read(262144)
                    if not chunk:
                        break
                    lines += chunk.count(b"\n")
                    last_byte = chunk[-1:]
            except OSError:
                return size_text, "[unreadable]", size, modified
    if last_byte != b"\n":
        lines += 1
    return size_text, f"{lines:,} lines", size, modified


def _get_tree_entries(path, git_repo, color_enabled=False):
    """Get entries to include in the tree with cached type information."""
    typed_entries = []
    try:
        # Use os.scandir() instead of Path.iterdir(): DirEntry caches
        # filesystem metadata, reducing extra system calls for type checks.
        entries = os.scandir(path)
    except PermissionError:
        return None
    with entries:
        for dir_entry in entries:
            if dir_entry.is_symlink():
                continue
            is_dir = dir_entry.is_dir(follow_symlinks=False)
            is_file = dir_entry.is_file(follow_symlinks=False)
            entry_stat = None
            is_exe = False
            if color_enabled and is_file:
                with suppress(OSError):
                    entry_stat = dir_entry.stat(follow_symlinks=False)
                    is_exe = bool(entry_stat.st_mode & 0o111)
            typed_entries.append(
                (
                    dir_entry.path,
                    dir_entry.name,
                    is_dir,
                    is_file,
                    is_exe,
                    entry_stat,
                )
            )
    if git_repo is not None:
        typed_entries = [item for item in typed_entries if item[1] != ".git"]
        if git_repo.enabled and git_repo.repo_root is not None:
            paths = [Path(item[0]) for item in typed_entries]
            directory_flags = {
                path: item[2] for path, item in zip(paths, typed_entries, strict=True)
            }
            ignored = git_repo.ignored_many(paths, directory_flags)
            typed_entries = [
                item
                for item, path in zip(typed_entries, paths, strict=True)
                if path not in ignored
            ]
    typed_entries.sort(key=lambda item: (item[3], item[1].casefold()))
    return [
        (Path(entry_path), name, is_dir, is_file, is_exe, entry_stat)
        for entry_path, name, is_dir, is_file, is_exe, entry_stat in typed_entries
    ]


def _matches_pattern(path, pattern):
    """Match a relative path using a case-sensitive glob."""
    return pattern is not None and fnmatch.fnmatchcase(path, pattern)


def _scan_tree(
    path,
    git_repo,
    show_metadata,
    show_modified,
    include_pattern=None,
    exclude_pattern=None,
    include_regex=None,
    exclude_regex=None,
    max_depth=None,
    depth=0,
    root=None,
    relative_prefix="",
    color_enabled=False,
    git_status=None,
):
    """Scan and filter the tree, returning nodes for rendering.

    Identifies executable files when colored output is enabled and attaches
    Git status information to file nodes when available.

    The starting directory has depth 0. Its immediate entries have depth 1.
    Directories at the depth limit are shown without descending into them.
    Include/exclude patterns and regular expressions match paths relative to
    the starting directory. Directories are retained only when they contain
    matching files. Directory sizes include only files within the permitted
    depth that pass the include/exclude filters.
    """
    if root is None:
        path = path.resolve()
        root = path
    if max_depth is not None and depth >= max_depth:
        return []
    entries = _get_tree_entries(path, git_repo, color_enabled)
    if entries is None:
        return [
            {
                "name": "[permission denied]",
                "kind": "error",
                "children": [],
                "size": 0,
                "info": None,
                "modified": None,
                "contains_match": False,
            }
        ]
    nodes = []
    has_include = include_pattern is not None or include_regex is not None
    for entry, name, is_dir, is_file, is_exe, entry_stat in entries:
        relative_path = f"{relative_prefix}/{name}" if relative_prefix else name
        if _matches_pattern(relative_path, exclude_pattern):
            continue
        if exclude_regex is not None and exclude_regex.search(relative_path):
            continue
        if is_dir:
            entry_depth = depth + 1
            if max_depth is not None and entry_depth >= max_depth:
                children = []
            else:
                children = _scan_tree(
                    entry,
                    git_repo,
                    show_metadata,
                    show_modified,
                    include_pattern,
                    exclude_pattern,
                    include_regex,
                    exclude_regex,
                    max_depth,
                    entry_depth,
                    root,
                    relative_path,
                    color_enabled,
                    git_status,
                )
            contains_match = any(child["contains_match"] for child in children)
            if has_include and not contains_match:
                continue
            size = (
                sum(child["size"] or 0 for child in children) if show_metadata else None
            )
            nodes.append(
                {
                    "name": name,
                    "kind": "directory",
                    "children": children,
                    "size": size,
                    "info": None,
                    "modified": None,
                    "contains_match": contains_match,
                    "is_exe": False,
                }
            )
            continue
        if not is_file:
            continue
        if include_pattern is not None and not _matches_pattern(
            relative_path,
            include_pattern,
        ):
            continue
        if include_regex is not None and not include_regex.search(relative_path):
            continue
        if show_metadata:
            size_text, info, size, modified = _file_metadata(
                entry, show_modified, entry_stat
            )
        else:
            size_text, info, size, modified = None, None, None, None
        git_path = (
            entry.relative_to(git_repo.repo_root).as_posix()
            if git_repo is not None and git_repo.enabled
            else None
        )
        staged, unstaged = (git_status or {}).get(git_path, (None, None))
        nodes.append(
            {
                "name": name,
                "kind": "file",
                "children": [],
                "size": size,
                "size_text": size_text,
                "info": info,
                "modified": modified if show_modified else None,
                "contains_match": True,
                "is_exe": is_exe,
                "git_status": (staged, unstaged),
            }
        )
    return nodes


def _collect_stats(nodes, stats):
    """Add node counts and sizes to the summary statistics."""
    for node in nodes:
        if node["kind"] == "directory":
            stats["directories"] += 1
            _collect_stats(node["children"], stats)
        elif node["kind"] == "file":
            stats["files"] += 1
            if stats["total_size"] is not None:
                stats["total_size"] += node["size"]


def _render_tree(
    nodes,
    prefix,
    rows,
    show_metadata,
    show_files,
    color_enabled,
):
    """Render tree rows with optional filesystem and Git status coloring."""
    visible = [node for node in nodes if show_files or node["kind"] != "file"]
    for index, node in enumerate(visible):
        is_last = index == len(visible) - 1
        connector = "└── " if is_last else "├── "
        tree_prefix = prefix + connector
        tree_name = tree_prefix + node["name"]
        colored_prefix = (
            f"{TREE_COLOR}{tree_prefix}{RESET}" if color_enabled else tree_prefix
        )
        if node["kind"] == "error":
            rows.append((tree_name, colored_prefix + node["name"], None, None))
            continue
        colored_name = _colorize(
            node["name"],
            node["kind"],
            node.get("is_exe", False),
            color_enabled,
        )
        colored_tree_name = colored_prefix + colored_name
        if node["kind"] == "directory":
            metadata = (
                (_format_size(node["size"]), None, None) if show_metadata else None
            )
            rows.append((tree_name, colored_tree_name, None, metadata))
            extension = "    " if is_last else "│   "
            _render_tree(
                node["children"],
                prefix + extension,
                rows,
                show_metadata,
                show_files,
                color_enabled,
            )
        elif show_files:
            staged, unstaged = node.get("git_status", (None, None))
            status = (staged or "") + (unstaged or "")
            status_color = GIT_STATUS_COLORS.get(unstaged or staged)
            colored_status = (
                f"{status_color}{status}{RESET}"
                if color_enabled and status_color
                else status
            )
            metadata = None
            if show_metadata:
                metadata = (
                    node["size_text"],
                    node["info"],
                    node["modified"],
                )
            rows.append((tree_name, colored_tree_name, colored_status, metadata))


def _collect_tree(
    path,
    prefix,
    stats,
    git_repo,
    rows,
    show_metadata,
    show_modified,
    show_files,
    include_pattern=None,
    exclude_pattern=None,
    include_regex=None,
    exclude_regex=None,
    max_depth=None,
    color_enabled=False,
):
    """Collect filtered tree rows, update statistics, and optionally enable colors."""
    if not show_metadata:
        stats["total_size"] = None
    git_status = git_repo.status_many() if git_repo is not None else {}
    nodes = _scan_tree(
        Path(path),
        git_repo,
        show_metadata,
        show_modified,
        include_pattern,
        exclude_pattern,
        include_regex,
        exclude_regex,
        max_depth,
        0,
        None,
        "",
        color_enabled,
        git_status,
    )
    _collect_stats(nodes, stats)
    _render_tree(nodes, prefix, rows, show_metadata, show_files, color_enabled)
    return sum(node["size"] or 0 for node in nodes)


def print_tree(
    directory,
    prefix="",
    stats=None,
    git_repo=None,
    show_metadata=True,
    show_modified=False,
    show_tree=True,
    show_files=True,
    include_pattern=None,
    exclude_pattern=None,
    include_regex=None,
    exclude_regex=None,
    max_depth=None,
    color_enabled=False,
):
    """Print the directory tree with aligned status markers and metadata."""
    if stats is None:
        stats = {"directories": 0, "files": 0, "total_size": 0}
    rows = []
    _collect_tree(
        Path(directory),
        prefix,
        stats,
        git_repo,
        rows,
        show_metadata,
        show_modified,
        show_files,
        include_pattern,
        exclude_pattern,
        include_regex,
        exclude_regex,
        max_depth,
        color_enabled,
    )
    if show_tree:
        max_width = max((len(tree_name) for tree_name, _, _, _ in rows), default=0)
        has_status = any(status for _, _, status, _ in rows)
        for tree_name, colored_tree_name, status, metadata in rows:
            output = colored_tree_name
            padding = " " * (max_width - len(tree_name))
            if has_status:
                status_width = len(status or "")
                if status and color_enabled:
                    status_width -= len(RESET)
                    status_width -= next(
                        (
                            len(color)
                            for color in GIT_STATUS_COLORS.values()
                            if status.startswith(color)
                        ),
                        0,
                    )
                output += f"{padding}  {status or ''}{' ' * (2 - status_width)} "
            elif metadata is not None:
                output += padding
            if metadata is not None:
                size_text, info, modified = metadata
                output += f"{size_text:>10}"
                if info is not None:
                    output += f"    {info:<12}"
                if modified is not None:
                    output += f"    {modified}"
            print(output)
    return stats


def print_summary(stats):
    """Print a summary of directory/file counts and total size."""
    directories = stats["directories"]
    files = stats["files"]
    total_size = stats["total_size"]
    directory_label = "directory" if directories == 1 else "directories"
    file_label = "file" if files == 1 else "files"
    summary = f"{directories:,} {directory_label} • {files:,} {file_label}"
    if total_size is not None:
        summary += f" • {_format_size(total_size)}"
    print(summary)


def _positive_int(value):
    """Parse a positive integer."""
    try:
        number = int(value)
    except ValueError:
        msg = "must be a positive integer"
        raise argparse.ArgumentTypeError(msg) from None
    if number < 1:
        msg = "must be at least 1"
        raise argparse.ArgumentTypeError(msg)
    return number


def parse_args(argv=None):
    """Parse command-line arguments."""

    def formatter(prog):
        return argparse.HelpFormatter(
            prog,
            max_help_position=36,
        )

    parser = argparse.ArgumentParser(
        description="Git-aware directory tree utility with metadata.",
        usage=f"{PROG} [OPTIONS] [directory]",
        formatter_class=formatter,
    )
    parser.add_argument(
        "directory",
        nargs="?",
        default=Path(),
        type=Path,
        help="directory to scan (default: current directory)",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"{PROG} {__version__}",
        help="show version information and exit",
    )
    parser.add_argument(
        "-a",
        "--all",
        action="store_true",
        help="show all entries, disable Git integration",
    )
    parser.add_argument(
        "-m",
        "--modified",
        action="store_true",
        help="show file modification times",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="don't show file metadata",
    )
    parser.add_argument(
        "-d",
        "--dirs",
        action="store_true",
        help="show directories only",
    )
    parser.add_argument(
        "-s",
        "--summary",
        action="store_true",
        help="show summary only",
    )
    parser.add_argument(
        "-i",
        "--include",
        metavar="PATTERN",
        help="include paths matching a glob pattern",
    )
    parser.add_argument(
        "-e",
        "--exclude",
        metavar="PATTERN",
        help="exclude paths matching a glob pattern",
    )
    parser.add_argument(
        "-I",
        "--include-regex",
        metavar="PATTERN",
        help="include paths matching a regular expression",
    )
    parser.add_argument(
        "-E",
        "--exclude-regex",
        metavar="PATTERN",
        help="exclude paths matching a regular expression",
    )
    parser.add_argument(
        "-D",
        "--depth",
        type=_positive_int,
        metavar="DEPTH",
        help="limit levels displayed below starting directory",
    )
    parser.add_argument(
        "-c",
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="colorize output (default: auto)",
    )
    return parser.parse_args(argv)


def main():
    try:
        args = parse_args()
        color_enabled = args.color == "always" or (
            args.color == "auto"
            and sys.stdout.isatty()
            and "NO_COLOR" not in os.environ
        )
        path = args.directory
        if not path.is_dir():
            print(f"Not a directory: {path}", file=sys.stderr)
            return 1
        try:
            include_regex = (
                re.compile(args.include_regex)
                if args.include_regex is not None
                else None
            )
            exclude_regex = (
                re.compile(args.exclude_regex)
                if args.exclude_regex is not None
                else None
            )
        except re.error as exc:
            print(f"Invalid regular expression: {exc}", file=sys.stderr)
            return 2
        # Only initialize Git support if it will be used
        git_repo = None if args.all else GitRepository(path)
        show_tree = not args.summary
        show_metadata = not args.quiet
        show_files = not args.dirs
        if show_tree:
            print(path)
        stats = print_tree(
            path,
            git_repo=git_repo,
            show_metadata=show_metadata,
            show_modified=args.modified,
            show_tree=show_tree,
            show_files=show_files,
            include_pattern=args.include,
            exclude_pattern=args.exclude,
            include_regex=include_regex,
            exclude_regex=exclude_regex,
            max_depth=args.depth,
            color_enabled=color_enabled,
        )
        if show_tree:
            print()
        print_summary(stats)
    except KeyboardInterrupt:
        print("\nInterrupted", file=sys.stderr)
        return 130
    else:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
