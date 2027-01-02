# treex

## Git-aware directory tree utility with metadata

Command-line utility for exploring directory trees, with file metadata, Git
ignore support, and Git status indicators.

- **Development:** [GitHub][github-repo]
- **Releases:** [PyPI][pypi-home]
- **License:** [MIT][mit-license]
- **Copyright:** © 2026-2027 [Corey Goldberg][github-profile]

----

## About

`treex` recursively scans a directory and displays its contents as a tree,
including file and directory metadata. It respects [Git's ignore rules][git-ignore],
displays Git status indicators, and supports terminal colors. Additional options
are available for filtering and customizing the output.

### Features

- Respects Git ignore rules inside Git repositories
- Displays Git status indicators for changed files
- Supports terminal colors for directories, executables, and Git status
- Displays human-readable file sizes
- Displays recursive directory sizes
- Displays line counts for text files
- Identifies binary and unreadable files by type
- Optionally displays modification timestamps
- Optionally includes or excludes paths using glob patterns
- Optionally includes or excludes paths using regular expressions
- Optionally limits the depth of the displayed tree

----

## Status

<table>
  <tr>
    <td>Latest Version</td>
    <td>
      <a href="https://pypi.org/project/treex-cli">
        <img src="https://img.shields.io/pypi/v/treex-cli.svg">
      </a>
    </td>
  </tr>
  <tr>
    <td>Tests</td>
    <td>
      <a href="https://github.com/cgoldberg/treex/actions/workflows/test.yml">
        <img src="https://github.com/cgoldberg/treex/actions/workflows/test.yml/badge.svg">
      </a>
    </td>
  </tr>
  <tr>
    <td>Supported Python Versions</td>
    <td>
      <a href="https://pypi.org/project/treex-cli">
        <img src="https://img.shields.io/pypi/pyversions/treex-cli">
      </a>
    </td>
  </tr>
</table>

----

## Requirements

- Python 3.13+
- UTF-8-compatible terminal

----

## Installation

### Python package managers

Install `treex` from [PyPI][pypi-home] using your preferred Python package
manager:

- **[pip][pypa-pip]:** `pip install treex-cli`
- **[pipx][pypa-pipx]:** `pipx install treex-cli`
- **[uv][uv-home]:** `uv tool install treex-cli`

After installation, the `treex` command is available on your `PATH`.

Prebuilt wheels are available for common platforms. See
[Platform Support](#platform-support) for details.

### Debian / Ubuntu

A prebuilt `.deb` package is available for 64-bit (amd64) systems running
Debian 13+ or Ubuntu 26.04+.

Download and install the [latest package][deb-download]:

```
wget https://github.com/cgoldberg/treex/releases/latest/download/treex_amd64.deb
sudo apt install ./treex_amd64.deb
```

----

## Git support

`treex` uses [Gitoxide][gitoxide-home] (`gix`), a native Rust implementation of
Git, to provide Git integration without invoking the Git executable. Git
does not need to be installed.

When the specified directory is inside a Git working tree, `treex` automatically
respects applicable `.gitignore` rules and displays Git status indicators for
changed files. Outside a Git working tree, Git integration is disabled.

----

## Usage

```
$ treex --help
usage: treex [OPTIONS] [directory]

Git-aware directory tree utility with metadata.

positional arguments:
  directory                        directory to scan (default: current directory)

options:
  -h, --help                       show this help message and exit
  -V, --version                    show version information and exit
  -a, --all                        show all entries, disable Git integration
  -m, --modified                   show file modification times
  -q, --quiet                      don't show file metadata
  -d, --dirs                       show directories only
  -s, --summary                    show summary only
  -i, --include PATTERN            include paths matching a glob pattern
  -e, --exclude PATTERN            exclude paths matching a glob pattern
  -I, --include-regex PATTERN      include paths matching a regular expression
  -E, --exclude-regex PATTERN      exclude paths matching a regular expression
  -D, --depth DEPTH                limit levels displayed below starting directory
  -c, --color {auto,always,never}  colorize output (default: auto)
```

### Filtering paths

Use `--include` and `--exclude` to filter paths by glob pattern:

```
treex --include '*.py'
treex --exclude 'tests/*.py'
treex --include '*.py' --exclude 'test_*.py'
```

Use `--include-regex` and `--exclude-regex` to filter paths by regular
expression:

```
treex --include-regex '^src/'
treex --exclude-regex '(^|/)tests/'
treex --include-regex '\.py$' --exclude-regex '(^|/)test_[^/]*\.py$'
```

Patterns match paths relative to the starting directory, using forward slashes
as separators. Matching is case-sensitive. Glob patterns use `*` to match any
characters, including directory separators. Regular expressions use Python's
regex syntax. Exclusions take precedence over inclusions.

Note: quote glob and regex patterns to prevent the shell from interpreting them
before `treex` receives them.

----

## Screenshot

![screenshot](https://raw.githubusercontent.com/cgoldberg/treex/refs/heads/main/docs/images/screenshot.png)

----

## Demo

![demo](https://raw.githubusercontent.com/cgoldberg/treex/refs/heads/main/docs/images/demo.gif)

----

## Platform support

### Python wheels

Prebuilt wheels are available for Python 3.13+ on the following platforms:

| Platform      | Architecture                  |
| ------------- | ----------------------------- |
| Linux (glibc) | x86_64, aarch64               |
| Linux (musl)  | x86_64, aarch64               |
| macOS         | Apple Silicon (ARM64)         |
| Windows       | 32-bit (x86), 64-bit (x86_64) |

These prebuilt [binary wheels][python-wheels] let you install the `treex-cli`
package without compiling the Rust extension yourself.

### Debian package

A single `.deb` package is provided for 64-bit (amd64) Linux systems running
Debian 13+ or Ubuntu 26.04+. The same package works on both distributions.

### Installing on other platforms

If a prebuilt binary is not available for your platform, you can install the
package from the [source distribution on PyPI][pypi-files] or directly from the
[source repository][github-repo]. This requires a Rust toolchain. For more
information about installing Rust, see the
[official Rust installation guide][rust-install].

[deb-download]: https://github.com/cgoldberg/treex/releases/latest/download/treex_amd64.deb
[git-ignore]: https://git-scm.com/docs/gitignore
[github-profile]: https://github.com/cgoldberg
[github-repo]: https://github.com/cgoldberg/treex
[gitoxide-home]: https://rustutils.com/tools/gitoxide
[mit-license]: https://raw.githubusercontent.com/cgoldberg/treex/refs/heads/main/LICENSE
[pypi-files]: https://pypi.org/project/treex-cli/#files
[pypi-home]: https://pypi.org/project/treex-cli
[pypa-pip]: https://pip.pypa.io
[pypa-pipx]: https://pipx.pypa.io
[python-wheels]: https://packaging.python.org/en/latest/specifications/binary-distribution-format
[rust-install]: https://www.rust-lang.org/tools/install
[uv-home]: https://docs.astral.sh/uv
