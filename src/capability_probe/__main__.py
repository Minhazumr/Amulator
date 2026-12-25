"""CLI entry point for capability_probe."""

from __future__ import annotations

import argparse
import json
import sys

from .probe import probe_capabilities


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="capability_probe",
        description="Probe host OS, RAM, KVM/virt, ADB, and Java; output CapabilityReport JSON.",
    )
    parser.add_argument(
        "--mode",
        choices=["auto", "render", "emulator", "device", "atl"],
        default="auto",
        help="Preferred mode to evaluate (default: auto).",
    )
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Emit single-line compact JSON instead of pretty-printed JSON.",
    )
    args = parser.parse_args(argv)
    report = probe_capabilities(preferred_mode=args.mode)
    indent = None if args.compact else 2
    sys.stdout.write(json.dumps(report, indent=indent) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
