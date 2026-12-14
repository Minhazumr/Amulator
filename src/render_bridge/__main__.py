"""CLI entry point for render_bridge Phase 0 stub."""

from __future__ import annotations

import argparse
import json
import sys

from .spike import render_phase0_spike


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="render_bridge",
        description="Run the Phase 0 render-bridge stub (synthetic sample tree + 1:1 PNG).",
    )
    parser.add_argument("--width", type=int, default=412, help="Viewport width in px (default: 412)")
    parser.add_argument("--height", type=int, default=915, help="Viewport height in px (default: 915)")
    args = parser.parse_args(argv)
    payload = render_phase0_spike(width=args.width, height=args.height)
    sys.stdout.write(json.dumps(payload, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
