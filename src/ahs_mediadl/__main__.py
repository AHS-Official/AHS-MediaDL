"""CLI entry point for AHS-MediaDL."""

from __future__ import annotations

import sys

from .app import AhsMediaDlApp


def main(argv: list[str] | None = None) -> int:
    app = AhsMediaDlApp()
    return app.run(argv if argv is not None else sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
