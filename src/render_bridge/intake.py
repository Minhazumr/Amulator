"""APK/AAB intake classification (stdlib zip inspection only).

Honesty notice: inspecting an archive's entry list is NOT rendering it.
Robolectric executes JVM bytecode from a unit-test classpath with merged
manifest/resources; an APK's ``classes.dex`` is Dalvik bytecode and an AAB
is a publishing bundle. This module therefore only classifies what was
handed in and reports, with structured codes, whether `render` could ever
use it as-is (it cannot, for a bare APK/AAB) or whether it must be routed
to `emulator`/`device` or rebuilt as a source/debug render bundle.
See docs/RENDER-SPIKE-PLAN.md section 4.
"""

from __future__ import annotations

import io
import pathlib
import uuid
import zipfile
from typing import Any

MAX_ENTRIES = 20_000
MAX_ENTRY_BYTES = 512 * 1024 * 1024
ZIP_MAGIC = b"PK\x03\x04"


def _err(
    code: str,
    category: str,
    message: str,
    hint: str,
    capability_gap: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "code": code,
        "category": category,
        "retryable": False,
        "mode": "render",
        "capability_gap": capability_gap,
        "message": message,
        "hint": hint,
        "audit_id": f"aud_{uuid.uuid4().hex[:16]}",
    }
    if details:
        out["details"] = details
    return out


def _is_unsafe_name(name: str) -> bool:
    parts = pathlib.PurePosixPath(name).parts
    return name.startswith(("/", "\\")) or ".." in parts


def classify_archive(data: bytes, filename: str = "") -> dict[str, Any]:
    """Classify raw APK/AAB bytes. Never extracts to disk."""
    report: dict[str, Any] = {
        "filename": filename,
        "kind": "unknown",
        "renderable_as_is": False,
        "inspect_only": True,
        "is_sample_data": False,
        "entries": 0,
        "dex_files": [],
        "native_abis": [],
        "has_manifest": False,
        "has_resources_arsc": False,
        "has_render_catalog": False,
        "errors": [],
        "warnings": [],
    }
    if not data.startswith(ZIP_MAGIC):
        report["errors"].append(
            _err("APK_INVALID", "validation", "Missing ZIP/APK magic bytes.",
                 "Provide a real .apk/.aab, or a source/debug render bundle.")
        )
        return report
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        infos = zf.infolist()
    except zipfile.BadZipFile as exc:
        report["errors"].append(
            _err("APK_INVALID", "validation", f"Unreadable ZIP archive: {exc}",
                 "Rebuild/re-download the artifact; do not retry as-is.")
        )
        return report

    names = [i.filename for i in infos]
    report["entries"] = len(names)
    if len(names) > MAX_ENTRIES:
        report["errors"].append(
            _err("APK_INVALID", "validation",
                 f"Archive has {len(names)} entries (cap {MAX_ENTRIES}).",
                 "Treat as hostile/corrupt; inspect offline before any use.")
        )
        return report
    unsafe = [n for n in names if _is_unsafe_name(n)]
    if unsafe:
        report["errors"].append(
            _err("PATH_TRAVERSAL_BLOCKED", "security",
                 f"Archive contains unsafe entry names: {unsafe[:3]}",
                 "Never extract this archive; quarantine it.")
        )
        return report
    oversized = [i.filename for i in infos if i.file_size > MAX_ENTRY_BYTES]
    if oversized:
        report["warnings"].append(
            f"Entries over {MAX_ENTRY_BYTES} bytes uncompressed: {oversized[:3]}"
        )

    name_set = set(names)
    suffix = pathlib.PurePosixPath(filename).suffix.lower()
    is_aab = "BundleConfig.pb" in name_set or any(
        n.startswith("base/manifest/") for n in names
    )
    is_apk = "AndroidManifest.xml" in name_set and any(
        n.startswith("classes") and n.endswith(".dex") for n in names
    )
    report["kind"] = "aab" if is_aab else "apk" if is_apk else "zip"
    if suffix in (".apk", ".aab") and report["kind"] not in (suffix[1:],):
        report["warnings"].append(
            f"Extension {suffix} does not match archive contents "
            f"(detected: {report['kind']})."
        )

    report["dex_files"] = sorted(
        n for n in names if n.rsplit("/", 1)[-1].startswith("classes")
        and n.endswith(".dex")
    )
    report["native_abis"] = sorted({
        n.split("/")[1] for n in names
        if n.startswith("lib/") and n.endswith(".so") and len(n.split("/")) > 2
    } | {
        n.split("/")[2] for n in names
        if "/lib/" in n and n.endswith(".so") and len(n.split("/")) > 3
    })
    report["has_manifest"] = (
        "AndroidManifest.xml" in name_set
        or "base/manifest/AndroidManifest.xml" in name_set
    )
    report["has_resources_arsc"] = any(n.endswith("resources.arsc") for n in names)
    report["has_render_catalog"] = any(
        n.endswith("render-catalog.json") for n in names
    )

    if report["kind"] == "zip":
        report["errors"].append(
            _err("APK_INVALID", "validation",
                 "ZIP is neither an APK (manifest + classes.dex) nor an AAB "
                 "(BundleConfig.pb / base module).",
                 "For render mode supply a debug/test render bundle instead.")
        )
        return report
    if report["native_abis"]:
        report["warnings"].append(
            "Native .so present for ABIs "
            + ", ".join(report["native_abis"])
            + "; render cannot execute Bionic .so (RENDER_NATIVE_SO_UNSUPPORTED "
              "if the app loads it). Escalate those flows to emulator/device."
        )
    # The core honest verdict: bare APK/AAB is never directly renderable.
    # Spec (tools.schema.json) uses CAPABILITY_UNSUPPORTED; preserve intake_code in details.
    report["errors"].append(
        _err(
            "CAPABILITY_UNSUPPORTED",
            "capability",
            f"Bare {report['kind'].upper()} cannot run in render mode: "
            "Robolectric needs JVM test-classpath bytecode plus merged "
            "manifest/resources, not dex/AAB modules.",
            "Rebuild a debug/test render bundle from source, or route this "
            "artifact to emulator/device"
            + (" (bundletool build-apks first for AAB)." if is_aab else "."),
            capability_gap="robolectric_classpath",
            details={"intake_code": "RENDER_APK_ONLY_OPAQUE"},
        )
    )
    return report


def classify_path(path: str | pathlib.Path) -> dict[str, Any]:
    """Classify an APK/AAB file on disk (read-only)."""
    p = pathlib.Path(path)
    return classify_archive(p.read_bytes(), filename=p.name)
