#!/usr/bin/env python3
# Copyright (c) 2026-2027 Corey Goldberg
# SPDX-License-Identifier: MIT


"""Profile treex and display the top functions by cumulative runtime.

Usage:
    uv run python scripts/profiler.py [--show-output] [treex arguments]

By default, suppresses treex stdout while profiling. Use --show-output
to display the tree as normal.

Adjust TOP_N to control how many functions are displayed.
"""

import cProfile
import os
import pstats
import sys
from contextlib import redirect_stdout
from pathlib import Path

import treex.treex as treex

TOP_N = 30


def main(show_output):
    profiler = cProfile.Profile()
    if show_output:
        profiler.runcall(treex.main)
    else:
        with Path(os.devnull).open("w") as sink, redirect_stdout(sink):
            profiler.runcall(treex.main)
    print()
    pstats.Stats(profiler).strip_dirs().sort_stats("cumulative").print_stats(TOP_N)


if __name__ == "__main__":
    args = sys.argv[1:]
    show_output = "--show-output" in args
    if show_output:
        args.remove("--show-output")
    sys.argv = ["treex", *args]
    main(show_output)
