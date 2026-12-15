//! Non-destructive capability probe -> CapabilityReport JSON.
//! Faithful port of src/capability_probe/probe.py (same blockers/hints).
//! Honesty: no silent TCG fallback; render != real Android; device has
//! no VM snapshots.

use crate::time::now_rfc3339;
use serde_json::{json, Value};
use std::path::PathBuf;
use std::process::Command;

const RENDER_FEATURES: &[&str] = &[
    "ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock", "time_mock",
    "locale_mock", "location_mock", "fast_reset", "app_data_reset",
];
const RENDER_UNSUPPORTED: &[&str] = &[
    "vm_snapshot", "native_ndk_binaries", "webview_chromium_parity", "binder_ipc_multiprocess",
    "hardware_sensors",
];
const EMULATOR_FEATURES: &[&str] = &[
    "ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock", "https_mitm",
    "time_mock", "locale_mock", "location_mock", "vm_snapshot", "fast_reset", "app_data_reset",
    "native_ndk_binaries", "webview_chromium_parity", "binder_ipc_multiprocess",
];
const DEVICE_FEATURES: &[&str] = &[
    "ui_tree", "tree_diff", "semantic_act", "screenshot", "logs", "network_mock",
    "app_data_reset", "native_ndk_binaries", "webview_chromium_parity", "binder_ipc_multiprocess",
    "hardware_sensors",
];
const DEVICE_UNSUPPORTED: &[&str] = &[
    "https_mitm", "time_mock", "locale_mock", "location_mock", "vm_snapshot", "fast_reset",
];

fn which(name: &str) -> Option<PathBuf> {
    let exts: &[&str] = if cfg!(windows) { &["", ".exe"] } else { &[""] };
    std::env::var_os("PATH").and_then(|paths| {
        std::env::split_paths(&paths).find_map(|dir| {
            exts.iter().map(|e| dir.join(format!("{name}{e}"))).find(|p| p.is_file())
        })
    })
}

fn run(bin: &PathBuf, args: &[&str]) -> (i32, String, String) {
    match Command::new(bin).args(args).output() {
        Ok(o) => (
            o.status.code().unwrap_or(127),
            String::from_utf8_lossy(&o.stdout).into_owned(),
            String::from_utf8_lossy(&o.stderr).into_owned(),
        ),
        Err(e) => (127, String::new(), e.to_string()),
    }
}

fn ram_mb() -> Option<u64> {
    let text = std::fs::read_to_string("/proc/meminfo").ok()?;
    text.lines()
        .find(|l| l.starts_with("MemTotal:"))
        .and_then(|l| l.split_whitespace().nth(1))
        .and_then(|kb| kb.parse::<u64>().ok())
        .map(|kb| kb / 1024)
}

fn java_version() -> Option<String> {
    let bin = which("java")?;
    let (rc, out, err) = run(&bin, &["-version"]);
    if rc != 0 {
        return None;
    }
    let text = format!("{err}\n{out}");
    if let Some(i) = text.find("version \"") {
        let rest = &text[i + 9..];
        if let Some(end) = rest.find('"') {
            return Some(rest[..end].to_string());
        }
    }
    text.split_whitespace()
        .skip_while(|w| !w.eq_ignore_ascii_case("openjdk"))
        .nth(1)
        .map(str::to_string)
}

fn adb_states() -> (Option<String>, Vec<String>, Vec<String>, Vec<String>) {
    let Some(bin) = which("adb") else {
        return (None, vec![], vec![], vec![]);
    };
    let path = bin.display().to_string();
    let (rc, out, _) = run(&bin, &["devices", "-l"]);
    if rc != 0 {
        return (Some(path), vec![], vec![], vec![]);
    }
    let (mut auth, mut unauth, mut off) = (vec![], vec![], vec![]);
    for line in out.lines() {
        let mut p = line.split_whitespace();
        if let (Some(serial), Some(state)) = (p.next(), p.next()) {
            match state {
                "device" => auth.push(serial.to_string()),
                "unauthorized" => unauth.push(serial.to_string()),
                "offline" => off.push(serial.to_string()),
                _ => {}
            }
        }
    }
    (Some(path), auth, unauth, off)
}

fn virt() -> (bool, Value) {
    let hypervisor = which("crosvm")
        .or_else(|| which("qemu-system-x86_64"))
        .or_else(|| which("qemu-system-aarch64"))
        .map(|p| p.display().to_string());
    if cfg!(target_os = "linux") {
        let exists = std::path::Path::new("/dev/kvm").exists();
        let rw = exists
            && std::fs::OpenOptions::new()
                .read(true)
                .write(true)
                .open("/dev/kvm")
                .is_ok();
        let ready = rw && hypervisor.is_some();
        (
            ready,
            json!({"os":"Linux","kvm_exists":exists,"kvm_rw":rw,
                   "hypervisor_bin":hypervisor,"virt_ready":ready,"slow_tcg_allowed":false}),
        )
    } else if cfg!(target_os = "macos") {
        let hv = Command::new("sysctl")
            .args(["-n", "kern.hv_support"])
            .output()
            .map(|o| o.status.success() && String::from_utf8_lossy(&o.stdout).trim() == "1")
            .unwrap_or(false);
        let ready = hv && hypervisor.is_some();
        (
            ready,
            json!({"os":"Darwin","hvf_supported":hv,"hypervisor_bin":hypervisor,
                   "virt_ready":ready,"slow_tcg_allowed":false}),
        )
    } else {
        // Windows WHPX probe not implemented in Python reference either.
        (
            false,
            json!({"os":std::env::consts::OS,"virt_ready":false,"slow_tcg_allowed":false,
                   "note":"Hardware virt probe not implemented for this OS"}),
        )
    }
}

pub fn probe_capabilities() -> Value {
    probe_preferred("auto")
}

pub fn probe_preferred(preferred: &str) -> Value {
    let host = json!({
        "os": std::env::consts::OS, "arch": std::env::consts::ARCH, "ram_mb": ram_mb(),
    });
    let render = match java_version() {
        Some(v) => json!({"available":true,"features":RENDER_FEATURES,"blocker":null,
            "hint":null,"details":{"host":host,"jvm":v,"robolectric_pack":"not_probed",
            "not_real_android":true}}),
        None => json!({"available":false,"features":[],"blocker":"CAPABILITY_UNSUPPORTED",
            "hint":"Install JRE/JDK 17+ for Robolectric render mode (Phase 0 stub only without JRE)",
            "details":{"host":host,"jvm":null,"not_real_android":true}}),
    };
    let (virt_ready, virt_details) = virt();
    let emulator = if virt_ready {
        json!({"available":true,"features":EMULATOR_FEATURES,"blocker":null,"hint":null,
               "details":virt_details})
    } else {
        json!({"available":false,"features":[],"blocker":"NO_HARDWARE_VIRT",
            "hint":"Enable hardware virtualization (KVM/WHPX/HVF) + hypervisor, or attach an authorized ADB device",
            "details":virt_details})
    };
    let (adb_bin, auth, unauth, off) = adb_states();
    let device = if !auth.is_empty() {
        json!({"available":true,"features":DEVICE_FEATURES,"blocker":null,"hint":null,
            "details":{"adb_bin":adb_bin,"authorized_serials":auth,"vm_snapshots_supported":false}})
    } else if !unauth.is_empty() {
        json!({"available":false,"features":[],"blocker":"DEVICE_UNAUTHORIZED",
            "hint":"Accept the USB debugging RSA prompt on the connected Android device",
            "details":{"adb_bin":adb_bin,"unauthorized":unauth}})
    } else if !off.is_empty() {
        json!({"available":false,"features":[],"blocker":"DEVICE_OFFLINE",
            "hint":"Reconnect the Android device or restart adb server",
            "details":{"adb_bin":adb_bin,"offline":off}})
    } else {
        json!({"available":false,"features":[],"blocker":"NO_ADB_DEVICE",
            "hint": if adb_bin.is_none() {
                "Install adb and connect an Android device with USB debugging enabled"
            } else {
                "Connect an Android device with USB debugging enabled and accept the RSA prompt"
            },
            "details":{"adb_bin":adb_bin}})
    };
    let modes = json!({"render":render,"emulator":emulator,"device":device});
    let (selected, reason, unsupported) = select_mode(&modes, preferred);
    json!({
        "selected_mode": selected, "reason": reason, "probed_at": now_rfc3339(),
        "modes": modes, "unsupported_in_selected_mode": unsupported,
    })
}

fn select_mode(modes: &Value, preferred: &str) -> (String, String, Value) {
    let unsupported = |m: &str| match m {
        "render" => json!(RENDER_UNSUPPORTED),
        "emulator" => json!(["hardware_sensors"]),
        "device" => json!(DEVICE_UNSUPPORTED),
        _ => json!([]),
    };
    if ["render", "emulator", "device"].contains(&preferred) {
        if modes[preferred]["available"] == true {
            return (
                preferred.into(),
                format!("Explicitly requested '{preferred}' mode is available"),
                unsupported(preferred),
            );
        }
        return (
            "none".into(),
            format!(
                "Requested '{preferred}' mode unavailable: {}",
                modes[preferred]["blocker"].as_str().unwrap_or("unknown")
            ),
            json!([]),
        );
    }
    for (mode, reason) in [
        ("emulator", "Hardware virtualization and hypervisor binary available"),
        ("device", "Authorized ADB device attached; hardware virtualization unavailable"),
        ("render", "JRE available for render mode; hardware virtualization and ADB device unavailable"),
    ] {
        if modes[mode]["available"] == true {
            return (mode.into(), reason.into(), unsupported(mode));
        }
    }
    (
        "none".into(),
        "No mode viable: no hardware virt, no authorized ADB device, and no JRE found".into(),
        json!([]),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn report_shape_and_honesty() {
        let r = probe_capabilities();
        for m in ["render", "emulator", "device"] {
            assert!(r["modes"][m]["available"].is_boolean());
            assert!(r["modes"][m].get("blocker").is_some());
        }
        assert_eq!(r["modes"]["render"]["details"]["not_real_android"], true);
        assert!(r["probed_at"].as_str().unwrap().ends_with('Z'));
    }
    #[test]
    fn preferred_unavailable_is_none() {
        let modes = json!({"render":{"available":false,"blocker":"X"},
            "emulator":{"available":false,"blocker":"Y"},"device":{"available":false,"blocker":"Z"}});
        assert_eq!(select_mode(&modes, "render").0, "none");
    }
}
