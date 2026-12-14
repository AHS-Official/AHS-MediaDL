#!/usr/bin/env python3
"""Direct launcher for AHS-MediaDL without requiring installation."""

import os
import sys

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(ROOT_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from ahs_mediadl.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main())
