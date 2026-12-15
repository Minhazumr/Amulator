#!/usr/bin/env python3
"""Size/RAM gate (ADR-001 G1, ARCHITECTURE.md §8 core budget).

Budgets: download <= 35 MiB per core artifact, unpacked <= 90 MiB,
idle core RAM <= 120 MiB. Over budget = exit 1 (owner decision, never
a silent relabel). RAM is measured by spawning the headless MCP
binary, sending `initialize`, and sampling RSS (Linux /proc, macOS
`ps`). On other platforms RAM is reported NOT MEASURED and, with
--require-ram, fails rather than pretending to pass.

Usage:
  size_ram_gate.py [--max-download-mib 35] [--max-unpacked-mib 90]
                   [--ram-binary PATH] [--max-ram-mib 120]
                   [--require-ram] [--json] ARTIFACT...
Directories count as unpacked size; files as download size.
"""
import argparse
import json
import pathlib
import subprocess
import sys
import time

MIB = 1024 * 1024


def path_size(path: pathlib.Path) -> int:
    if path.is_dir():
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return path.stat().st_size


def parse_vmrss_kib(status_text: str):
    for line in status_text.splitlines():
        if line.startswith("VmRSS:"):
            parts = line.split()
            return int(parts[1]) if len(parts) >= 2 else None
    return None


def sample_rss_kib(pid: int):
    proc = pathlib.Path(f"/proc/{pid}/status")
    if proc.is_file():
        return parse_vmrss_kib(proc.read_text(errors="replace"))
    try:  # macOS / BSD
        out = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
        return int(out) if out.isdigit() else None
    except (OSError, subprocess.SubprocessError):
        return None


def measure_idle_ram_mib(binary: str, settle_s: float = 0.5):
    """Spawn MCP stdio binary, initialize, sample RSS. None = unmeasured."""
    proc = subprocess.Popen(
        [binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, text=True,
    )
    try:
        proc.stdin.write(json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {},
        }) + "\n")
        proc.stdin.flush()
        line = proc.stdout.readline()  # blocks until the reply frame
        if not line or '"result"' not in line:
            return None
        time.sleep(settle_s)
        kib = sample_rss_kib(proc.pid)
        return None if kib is None else kib / 1024
    except (OSError, ValueError):
        return None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("artifacts", nargs="+", help="files (download) / dirs (unpacked)")
    ap.add_argument("--max-download-mib", type=float, default=35)
    ap.add_argument("--max-unpacked-mib", type=float, default=90)
    ap.add_argument("--ram-binary", help="headless binary to spawn for idle RSS")
    ap.add_argument("--max-ram-mib", type=float, default=120)
    ap.add_argument("--require-ram", action="store_true",
                    help="fail if RAM could not be measured on this platform")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    rows, failures = [], []
    for name in args.artifacts:
        path = pathlib.Path(name)
        if not path.exists():
            failures.append(f"missing artifact: {name}")
            continue
        size_mib = path_size(path) / MIB
        budget = args.max_unpacked_mib if path.is_dir() else args.max_download_mib
        ok = size_mib <= budget
        rows.append({"artifact": name, "kind": "unpacked" if path.is_dir() else "download",
                     "mib": round(size_mib, 3), "budget_mib": budget, "ok": ok})
        if not ok:
            failures.append(f"{name}: {size_mib:.2f} MiB > {budget} MiB budget")

    ram = None
    if args.ram_binary:
        ram = measure_idle_ram_mib(args.ram_binary)
        if ram is None:
            msg = f"RAM NOT MEASURED for {args.ram_binary} on this platform"
            (failures if args.require_ram else rows).append(
                msg if args.require_ram else
                {"artifact": args.ram_binary, "kind": "ram", "mib": None,
                 "budget_mib": args.max_ram_mib, "ok": None})
        else:
            ok = ram <= args.max_ram_mib
            rows.append({"artifact": args.ram_binary, "kind": "ram",
                         "mib": round(ram, 3), "budget_mib": args.max_ram_mib, "ok": ok})
            if not ok:
                failures.append(f"{args.ram_binary}: idle RSS {ram:.2f} MiB > {args.max_ram_mib} MiB")

    if args.json:
        print(json.dumps({"rows": rows, "failures": failures}, indent=2))
    else:
        for r in rows:
            mib = "not measured" if r["mib"] is None else f"{r['mib']:.3f} MiB"
            mark = "?" if r["ok"] is None else ("PASS" if r["ok"] else "FAIL")
            print(f"{mark} {r['kind']:8} {r['artifact']}: {mib} (budget {r['budget_mib']} MiB)")
        for f in failures:
            print(f"FAIL {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
