//! Connects: the modules below into one library for the `hostd` and `hostctl` binaries.
//!
//! hostd v2: glue between desktop entries, Podman Quadlet, systemd, `PipeWire`,
//! sway and the TV shell. See `plan-v2.md`: every module states what it
//! connects; anything a standard tool does is left to it.

pub mod api;
pub mod catalog;
pub mod cmd;
pub mod gpu;
pub mod host;
pub mod ini;
pub mod secrets;
pub mod sys;
pub mod units;
