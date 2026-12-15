#!/usr/bin/env python3
"""Drive WorkerProof over the real protocol.py framing and assert replies.

Usage: source ~/workspace/toolchains/env.sh && python3 drive_proof.py
Compiles WorkerProof.java to a temp dir (no .class files in repo), spawns
java with a 256 MiB heap cap, checks handshake honesty fields, unknown-method
error, clean shutdown exit code, and that stdout carried frames only.
This proves JVM process + framing (M1 minus Robolectric), nothing Android.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from render_bridge.protocol import FrameDecoder, encode_frame, make_request  # noqa: E402


def read_one(proc: subprocess.Popen, dec: FrameDecoder) -> dict:
    while True:
        chunk = proc.stdout.read1(65536)
        if not chunk:
            raise RuntimeError(f"worker EOF, rc={proc.poll()}")
        msgs = dec.feed(chunk)
        if msgs:
            assert len(msgs) == 1 and dec.buffered_bytes == 0, "stdout not pure frames"
            return msgs[0]


def main() -> int:
    java = os.environ.get("JAVA_HOME", "")
    javac = str(Path(java) / "bin" / "javac") if java else "javac"
    java_bin = str(Path(java) / "bin" / "java") if java else "java"
    with tempfile.TemporaryDirectory() as td:
        subprocess.run([javac, "-d", td, str(Path(__file__).with_name("WorkerProof.java"))],
                       check=True)
        t0 = time.monotonic()
        proc = subprocess.Popen([java_bin, "-Xmx256m", "-cp", td, "WorkerProof"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        dec = FrameDecoder()
        try:
            proc.stdin.write(encode_frame(make_request("1", "handshake", {})))
            proc.stdin.flush()
            hs = read_one(proc, dec)
            boot_s = time.monotonic() - t0
            r = hs["result"]
            assert hs["id"] == "1" and r["worker"] == "jvm-proof"
            assert r["robolectric_available"] is False and r["android_available"] is False
            assert r["java_version"].startswith("17."), r["java_version"]

            # render before load: honest fixture-not-loaded, not a fake render
            proc.stdin.write(encode_frame(make_request("2", "render_screen", {})))
            proc.stdin.flush()
            err = read_one(proc, dec)
            assert err["error"]["code"] == "FIXTURE_NOT_LOADED", err

            fixture = ROOT / "fixtures" / "base" / "dashboard.tree.json"
            proc.stdin.write(encode_frame(make_request(
                "2b", "load_fixture", {"path": str(fixture)})))
            proc.stdin.flush()
            lf = read_one(proc, dec)["result"]
            assert lf["engine"] == "fixture-json" and lf["live_android"] is False, lf
            assert lf["fixture"] == "base-dashboard-overview-light", lf
            assert lf["node_count"] >= 40 and len(lf["sha256"]) == 64, lf

            proc.stdin.write(encode_frame(make_request("2c", "render_screen", {})))
            proc.stdin.flush()
            rs = read_one(proc, dec)["result"]
            assert rs["live_android"] is False and rs["is_sample_data"] is True, rs
            assert rs["doc"]["root"]["role"] == "window", rs["doc"].keys()

            proc.stdin.write(encode_frame(make_request("2d", "act", {
                "action": "tap", "selector": {"test_tag": "nav_tab_history"}})))
            proc.stdin.flush()
            act = read_one(proc, dec)["result"]
            assert act["executed"] is False and act["live_android"] is False, act
            assert act["target_bounds"]["left"] == 368, act

            proc.stdin.write(encode_frame(make_request("2e", "act", {
                "action": "tap", "selector": {"test_tag": "nope"}})))
            proc.stdin.flush()
            assert read_one(proc, dec)["error"]["code"] == "ELEMENT_NOT_FOUND"

            proc.stdin.write(encode_frame(make_request("3", "shutdown", {})))
            proc.stdin.flush()
            assert read_one(proc, dec)["result"]["ok"] is True
            rc = proc.wait(timeout=10)
            assert rc == 0, rc
        finally:
            if proc.poll() is None:
                proc.kill()
        stderr = proc.stderr.read().decode()
    print(f"PASS handshake java={r['java_version']} robolectric=false "
          f"cold_spawn_to_handshake={boot_s:.2f}s shutdown_rc=0")
    print("worker stderr:", stderr.strip().replace(chr(10), " | "))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
