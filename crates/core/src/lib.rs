//! Amulator shared core. No GUI/webview dependency (ADR-001).
//! Python stubs in `src/` are the reference; this ports their contract.

pub mod errors;
pub mod probe;
pub mod render;
pub mod state;
pub mod time;
pub mod tools;

pub use probe::probe_capabilities;
pub use state::app_state;
pub use tools::{list_mcp_tools, TOOL_NAMES};
