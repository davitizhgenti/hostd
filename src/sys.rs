//! Connects: the menu's sound and screen settings → `PipeWire` (`wpctl`,
//! `pw-dump`) and sway (`swaymsg`).

use crate::cmd;
use serde_json::{Value, json};

const SINK: &str = "@DEFAULT_AUDIO_SINK@";

/// `swaymsg args`. hostd may have started before sway: without `SWAYSOCK`,
/// the newest sway socket in the runtime directory is used.
/// `swaymsg` with `args`, on the session's socket even when `SWAYSOCK` is not set.
pub(crate) fn swaymsg_command(args: &[&str]) -> tokio::process::Command {
    let mut c = tokio::process::Command::new("swaymsg");
    if std::env::var_os("SWAYSOCK").is_none()
        && let Some(sock) = newest_sway_socket()
    {
        c.args(["-s", &sock]);
    }
    c.args(args);
    c
}

/// A sway query (`-t get_tree`, ...) as JSON.
pub(crate) async fn sway_json(args: &[&str]) -> Result<Value, String> {
    let out = sway(args, None).await?;
    serde_json::from_str(&out).map_err(|e| format!("swaymsg: {e}"))
}

/// Runs one sway command line (`;`-separated commands).
pub(crate) async fn sway_command(command: &str) -> Result<(), String> {
    sway(&[command], None).await.map(|_| ())
}

async fn sway(args: &[&str], stdin: Option<&[u8]>) -> Result<String, String> {
    let mut full: Vec<String> = Vec::new();
    if std::env::var_os("SWAYSOCK").is_none()
        && let Some(sock) = newest_sway_socket()
    {
        full.extend(["-s".to_string(), sock]);
    }
    full.extend(args.iter().map(|a| (*a).to_string()));
    let refs: Vec<&str> = full.iter().map(String::as_str).collect();
    cmd::run("swaymsg", &refs, stdin).await
}

/// Whether a sway session is there to talk to (its socket).
pub(crate) fn sway_running() -> bool {
    std::env::var_os("SWAYSOCK").is_some() || newest_sway_socket().is_some()
}

fn newest_sway_socket() -> Option<String> {
    let dir = std::env::var_os("XDG_RUNTIME_DIR")?;
    std::fs::read_dir(dir)
        .ok()?
        .flatten()
        .filter(|e| e.file_name().to_string_lossy().starts_with("sway-ipc."))
        .max_by_key(|e| e.metadata().and_then(|m| m.modified()).ok())
        .map(|e| e.path().to_string_lossy().into_owned())
}

/// The sound state: `{available, percent, muted, outputs: [{name, description, default}]}`.
pub async fn audio() -> Value {
    let Ok(vol) = cmd::run("wpctl", &["get-volume", SINK], None).await else {
        return json!({"available": false});
    };
    let (percent, muted) = parse_volume(&vol).unwrap_or((0, false));
    let outputs = match cmd::run("pw-dump", &[], None).await {
        Ok(dump) => sinks(&dump)
            .into_iter()
            .map(|s| json!({"name": s.name, "description": s.description, "default": s.default}))
            .collect(),
        Err(_) => Vec::new(),
    };
    json!({"available": true, "percent": percent, "muted": muted, "outputs": outputs})
}

/// The screens: `{outputs: [...], gpu_memory: {used, total}}`, in the shape
/// the shell reads (refresh in Hz).
pub async fn display() -> Value {
    let outputs = sway(&["-t", "get_outputs", "-r"], None)
        .await
        .ok()
        .and_then(|s| serde_json::from_str::<Value>(&s).ok())
        .map_or_default(|v| outputs(&v));
    let mut v = json!({"outputs": outputs});
    if let Some((used, total)) = crate::gpu::memory().await {
        v["gpu_memory"] = json!({"used": used, "total": total});
    }
    v
}

/// Runs a settings action (`audio.*`, `display.*`); the event type it changes.
pub async fn action(kind: &str, args: &Value) -> Result<&'static str, String> {
    let s = |k: &str| args.get(k).map_or_default(|v| v.as_str().map_or_else(|| v.to_string(), String::from));
    match kind {
        "audio.volume.set" => {
            let p = s("percent");
            let arg = volume_arg(&p).ok_or(format!("percent: {p:?} is not a number or +N/-N"))?;
            cmd::run("wpctl", &["set-volume", "-l", "1.0", SINK, &arg], None).await.map(|_| "audio.changed")
        }
        "audio.mute.set" => {
            let m = match args.get("muted") {
                Some(Value::Bool(true)) => "1",
                Some(Value::Bool(false)) => "0",
                _ => "toggle",
            };
            cmd::run("wpctl", &["set-mute", SINK, m], None).await.map(|_| "audio.changed")
        }
        "audio.output.set" => {
            let name = s("output");
            let dump = cmd::run("pw-dump", &[], None).await?;
            let sink = sinks(&dump).into_iter().find(|x| x.name == name).ok_or(format!("no sound output {name:?}"))?;
            cmd::run("wpctl", &["set-default", &sink.id.to_string()], None).await.map(|_| "audio.changed")
        }
        "display.mode" => {
            let (out, mode) = (s("output"), s("mode"));
            let hz = if mode.contains('@') { "Hz" } else { "" };
            sway(&["output", &out, "mode", &format!("{mode}{hz}")], None).await.map(|_| "display.mode")
        }
        "display.power" => {
            let on = args.get("on").and_then(Value::as_bool).unwrap_or(true);
            sway(&["output", "*", "power", if on { "on" } else { "off" }], None).await.map(|_| "display.power")
        }
        _ => Err(format!("unknown action {kind:?}")),
    }
}

/// Brings the app whose windows have app ID or class `window` to the front:
/// its workspace (`windows`), else its window wherever it is.
pub async fn focus(window: &str) -> Result<(), String> {
    let ws = crate::windows::workspace(&window.to_lowercase());
    let shown = sway_json(&["-t", "get_workspaces"]).await?;
    if shown.as_array().is_some_and(|l| l.iter().any(|w| w["name"] == ws.as_str())) {
        return sway_command(&format!("workspace \"{ws}\"")).await;
    }
    let name = regex_literal(window);
    if sway_command(&format!("[app_id=\"(?i)^{name}$\"] focus")).await.is_ok() {
        return Ok(());
    }
    sway_command(&format!("[class=\"(?i)^{name}$\"] focus")).await
}

/// Asks every window with app ID or class `window` to close (as its close button would).
pub async fn close_windows(window: &str) -> Result<(), String> {
    let name = regex_literal(window);
    let by_app = sway_command(&format!("[app_id=\"(?i)^{name}$\"] kill")).await;
    let by_class = sway_command(&format!("[class=\"(?i)^{name}$\"] kill")).await;
    by_app.or(by_class)
}

/// `window` as a literal in a sway criterion (a PCRE): its special characters escaped.
fn regex_literal(window: &str) -> String {
    const SPECIAL: &str = "\\.^$|?*+()[]{}\"";
    window.chars().flat_map(|c| if SPECIAL.contains(c) { vec!['\\', c] } else { vec![c] }).collect()
}

/// Goes back to the workspace that was in front before.
pub async fn back() -> Result<(), String> {
    sway(&["workspace", "back_and_forth"], None).await.map(|_| ())
}

/// `Volume: 0.40 [MUTED]` → (40, true).
fn parse_volume(s: &str) -> Option<(u8, bool)> {
    let num = s.split_whitespace().nth(1)?.parse::<f64>().ok()?;
    let pct = (num * 100.0).round().clamp(0.0, 150.0);
    #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
    Some((pct as u8, s.contains("[MUTED]")))
}

/// `+5` → `5%+`, `-5` → `5%-`, `40` → `40%`.
fn volume_arg(p: &str) -> Option<String> {
    let (num, suffix) = match p.as_bytes().first() {
        Some(b'+') => (&p[1..], "%+"),
        Some(b'-') => (&p[1..], "%-"),
        _ => (p, "%"),
    };
    num.parse::<u8>().ok().map(|n| format!("{n}{suffix}"))
}

#[derive(Debug, PartialEq, Eq)]
struct Sink {
    id: u64,
    name: String,
    description: String,
    default: bool,
}

/// The audio sinks of a `pw-dump`, with which is the default.
fn sinks(dump: &str) -> Vec<Sink> {
    let Ok(Value::Array(objs)) = serde_json::from_str::<Value>(dump) else {
        return Vec::new();
    };
    let default = objs
        .iter()
        .filter_map(|o| o.get("metadata").and_then(Value::as_array))
        .flatten()
        .find(|m| m.get("key").and_then(Value::as_str) == Some("default.audio.sink"))
        .and_then(|m| m.pointer("/value/name"))
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string();
    objs.iter()
        .filter(|o| o.pointer("/info/props/media.class").and_then(Value::as_str) == Some("Audio/Sink"))
        .filter_map(|o| {
            let props = o.pointer("/info/props")?;
            let name = props.get("node.name")?.as_str()?.to_string();
            Some(Sink {
                id: o.get("id")?.as_u64()?,
                description: props.get("node.description").and_then(Value::as_str).unwrap_or(&name).to_string(),
                default: name == default,
                name,
            })
        })
        .collect()
}

/// sway's outputs in the shell's shape: refresh in Hz, modes as `{width, height, refresh}`.
fn outputs(v: &Value) -> Vec<Value> {
    let mode = |m: &Value| {
        #[allow(clippy::cast_precision_loss)]
        let hz = m.get("refresh").and_then(Value::as_u64).map_or(0.0, |r| (r as f64 / 10.0).round() / 100.0);
        json!({"width": m.get("width"), "height": m.get("height"), "refresh": hz})
    };
    v.as_array()
        .into_iter()
        .flatten()
        .map(|o| {
            let cur = o.get("current_mode").map_or_default(mode);
            json!({
                "name": o.get("name"), "make": o.get("make"), "model": o.get("model"),
                "active": o.get("active").and_then(Value::as_bool).unwrap_or(false),
                "width": cur.get("width"), "height": cur.get("height"), "refresh": cur.get("refresh"),
                "modes": o.get("modes").and_then(Value::as_array).map_or_default(|ms| ms.iter().map(mode).collect::<Vec<_>>()),
            })
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn volume() {
        assert_eq!(parse_volume("Volume: 0.40\n"), Some((40, false)));
        assert_eq!(parse_volume("Volume: 1.00 [MUTED]"), Some((100, true)));
        assert_eq!(parse_volume("nope"), None);
        assert_eq!(volume_arg("+5").as_deref(), Some("5%+"));
        assert_eq!(volume_arg("-5").as_deref(), Some("5%-"));
        assert_eq!(volume_arg("40").as_deref(), Some("40%"));
        assert_eq!(volume_arg("loud"), None);
    }

    #[tokio::test]
    async fn bad_actions_are_refused_before_any_tool_runs() {
        assert_eq!(action("nope", &json!({})).await, Err("unknown action \"nope\"".into()));
        let e = action("audio.volume.set", &json!({"percent": "loud"})).await.expect_err("not a number");
        assert!(e.contains("percent"), "{e}");
    }

    #[test]
    fn sinks_from_pw_dump() {
        let dump = r#"[
          {"id": 40, "info": {"props": {"media.class": "Audio/Sink", "node.name": "hdmi", "node.description": "TV"}}},
          {"id": 41, "info": {"props": {"media.class": "Audio/Sink", "node.name": "analog"}}},
          {"id": 42, "info": {"props": {"media.class": "Audio/Source", "node.name": "mic"}}},
          {"id": 0, "metadata": [{"key": "default.audio.sink", "value": {"name": "hdmi"}}]}
        ]"#;
        let s = sinks(dump);
        assert_eq!(s.len(), 2);
        assert_eq!((s[0].id, s[0].description.as_str(), s[0].default), (40, "TV", true));
        assert_eq!((s[1].description.as_str(), s[1].default), ("analog", false));
        assert_eq!(sinks("not json"), Vec::new());
    }

    #[test]
    fn sway_outputs_in_hz() {
        let v: Value = serde_json::from_str(
            r#"[{"name": "HDMI-A-1", "make": "LG", "model": "TV", "active": true,
                 "current_mode": {"width": 1920, "height": 1080, "refresh": 60000},
                 "modes": [{"width": 1280, "height": 720, "refresh": 59940}]}]"#,
        )
        .expect("json");
        let o = &outputs(&v)[0];
        assert_eq!(o["refresh"], 60.0);
        assert_eq!(o["modes"][0]["refresh"], 59.94);
        assert_eq!(o["active"], true);
    }
}
