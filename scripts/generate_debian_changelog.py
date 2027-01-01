#!/usr/bin/env python3
# Copyright (c) 2026-2027 Corey Goldberg
# SPDX-License-Identifier: MIT


"""Generate the Debian changelog from project metadata."""

import os
import re
import tomllib
from datetime import datetime
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    name = os.environ.get("DEBFULLNAME")
    email = os.environ.get("DEBEMAIL")
    if not name or not email:
        raise SystemExit("Set DEBFULLNAME and DEBEMAIL before building.")
    with (ROOT / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]
    version = re.sub(r"\.dev(\d+)$", r"~dev\1", project["version"]) + "-1"
    changelog = (
        f"{project['name']} ({version}) unstable; urgency=medium\n"
        "\n"
        "  * Automated package build.\n"
        "\n"
        f" -- {name} <{email}>  {format_datetime(datetime.now().astimezone())}\n"
    )
    path = ROOT / "debian" / "changelog"
    path.write_text(changelog)
    print(f"Generated {path}")


if __name__ == "__main__":
    main()
