"""``python -m orbit.sdk.host`` entry point (prompt 03-04, RT-004)."""

from __future__ import annotations

import sys

from orbit.sdk.host.cli import main

if __name__ == "__main__":
    sys.exit(main())
