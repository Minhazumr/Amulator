//! amulator-mcp: headless MCP stdio binary (no webview, ADR-001 G3).
//! Usage: amulator-mcp [--probe|--version|--help]   (default: stdio MCP)
//! Stdout carries protocol frames only; logs go to stderr.

use amulator_mcp::{parse_error, McpServer};
use std::io::{BufRead, Write};

fn main() {
    let arg = std::env::args().nth(1);
    match arg.as_deref() {
        Some("--version" | "-V") => println!("amulator-mcp 0.1.0-spike"),
        Some("--probe") => {
            println!(
                "{}",
                serde_json::to_string_pretty(&amulator_core::probe_capabilities())
                    .unwrap_or_else(|_| "{}".into())
            );
        }
        Some("--help" | "-h") => {
            eprintln!("Usage: amulator-mcp [--probe|--version]  (default: MCP over stdio)")
        }
        Some(other) => {
            eprintln!("amulator-mcp: unknown argument '{other}' (try --help)");
            std::process::exit(2);
        }
        None => std::process::exit(run_stdio()),
    }
}

fn run_stdio() -> i32 {
    eprintln!("amulator-mcp 0.1.0: MCP stdio, render fixture engine (sample fixture, not real Android)");
    let stdin = std::io::stdin();
    let mut stdout = std::io::stdout().lock();
    let mut server = McpServer::new();
    for line in stdin.lock().lines() {
        let Ok(line) = line else { return 1 };
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        let resp = match serde_json::from_str::<serde_json::Value>(line) {
            Ok(msg) => server.handle_message(&msg),
            Err(e) => Some(parse_error(&e.to_string())),
        };
        if let Some(resp) = resp {
            if writeln!(stdout, "{resp}").is_err() || stdout.flush().is_err() {
                return 1;
            }
        }
    }
    0
}
