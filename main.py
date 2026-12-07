#!/usr/bin/env python3
"""Hand the finished keyframe sheet over to the grader.

The picture is already rendered and parked beside this script as
keyframes.jpg. Runtime work is deliberately boring: copy it into
the output folder under the name the grader expects, say where it
landed, and complain loudly if the artwork is not there.
"""

import os
import shutil
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ARTWORK = "keyframes.jpg"
EXPECTED_NAME = "entry.png"
DEFAULT_OUTPUT = "/output"


def output_directory() -> Path:
    configured = os.environ.get("MAKEFUN_OUTPUT_DIR", "").strip()
    return Path(configured) if configured else Path(DEFAULT_OUTPUT)


def hand_over() -> Path:
    artwork_path = SCRIPT_DIR / ARTWORK
    if not artwork_path.is_file():
        raise FileNotFoundError(
            f"{ARTWORK} not found next to main.py in {SCRIPT_DIR}"
        )

    # An empty file would sail through the copy and fail later in a
    # much more confusing place, so refuse it right here instead.
    expected_bytes = artwork_path.stat().st_size
    if expected_bytes == 0:
        raise OSError(f"{ARTWORK} exists but is empty; refusing to deliver it")

    folder = output_directory()
    folder.mkdir(parents=True, exist_ok=True)
    landed = folder / EXPECTED_NAME
    shutil.copyfile(artwork_path, landed)

    if landed.stat().st_size != expected_bytes:
        raise OSError(
            f"copy looks truncated: {landed} holds "
            f"{landed.stat().st_size} bytes, expected {expected_bytes}"
        )
    return landed


def main() -> int:
    try:
        landed = hand_over()
    except (FileNotFoundError, OSError) as failure:
        print(f"delivery failed: {failure}", file=sys.stderr)
        return 1
    print(landed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
