//! Connects: sway's window events (`swaymsg -t subscribe`) → one workspace per
//! app, and the host's list of the windows on screen.
//!
//! An app's first window goes to a workspace of its own (`hostd:<app>`), comes
//! to the front and fills the screen. Its later windows (Steam's friends list,
//! a dialog) go to the same workspace without coming to the front, so nothing
//! an app opens in the background is pushed in front of what is being used.
//! Bringing an app forward (`sys::focus`) shows its workspace.

use crate::host::Host;
use crate::units::Units;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;
use std::time::Duration;
use tokio::io::{AsyncBufReadExt, BufReader};

/// The app a window belongs to: its Wayland app ID, else its X11 class; lower case.
#[must_use]
pub fn key(con: &Value) -> Option<String> {
    let id = con["app_id"].as_str().filter(|s| !s.is_empty());
    let class = con["window_properties"]["class"].as_str().filter(|s| !s.is_empty());
    id.or(class).map(str::to_lowercase)
}

/// The workspace of an app's windows: its key, with only safe characters.
#[must_use]
pub fn workspace(key: &str) -> String {
    let safe: String =
        key.chars().map(|c| if c.is_ascii_alphanumeric() || "._-".contains(c) { c } else { '_' }).collect();
    format!("hostd:{safe}")
}

/// The screen apps are shown on: the first that is not a laptop's own panel
/// (eDP, LVDS, DSI), else the panel. (The shell picks the same: core/screens.py.)
#[must_use]
pub fn tv<'a>(outputs: &[&'a str]) -> Option<&'a str> {
    let internal = |n: &str| ["eDP", "LVDS", "DSI"].iter().any(|p| n.starts_with(p));
    outputs.iter().find(|n| !internal(n)).or_else(|| outputs.first()).copied()
}

/// How many windows each app has, and what to do as they come and go.
#[derive(Debug, Default)]
pub struct Placer {
    counts: BTreeMap<String, usize>,
    /// The windows of the apps hostd knows (lower case): only these are placed;
    /// any other (the TV's mirror on the laptop panel) is left to sway.
    pub known: BTreeSet<String>,
    /// The output an app's workspace goes to (the TV), if known.
    pub tv: Option<String>,
}

impl Placer {
    /// The windows already there (`swaymsg -t get_tree`), left where they are.
    #[must_use]
    pub fn seed(tree: &Value) -> Self {
        fn walk(n: &Value, out: &mut BTreeMap<String, usize>) {
            if n["pid"].is_number()
                && let Some(k) = key(n)
            {
                *out.entry(k).or_default() += 1;
            }
            for c in n["nodes"].as_array().into_iter().chain(n["floating_nodes"].as_array()).flatten() {
                walk(c, out);
            }
        }
        let mut counts = BTreeMap::new();
        walk(tree, &mut counts);
        Self { counts, ..Self::default() }
    }

    /// A window event: the sway command that places the window, if any.
    pub fn on_event(&mut self, ev: &Value) -> Option<String> {
        let con = &ev["container"];
        let k = key(con)?;
        match ev["change"].as_str()? {
            "new" => {
                let n = self.counts.entry(k.clone()).or_default();
                *n += 1;
                if !self.known.contains(&k) {
                    return None;
                }
                let id = con["id"].as_i64()?;
                let ws = workspace(&k);
                if *n > 1 {
                    return Some(format!("[con_id={id}] move container to workspace \"{ws}\""));
                }
                let to_tv =
                    self.tv.as_ref().map_or_else(String::new, |o| format!(" move workspace to output \"{o}\";"));
                Some(format!(
                    "[con_id={id}] move container to workspace \"{ws}\"; workspace \"{ws}\";{to_tv} [con_id={id}] fullscreen enable"
                ))
            }
            "close" => {
                if let Some(n) = self.counts.get_mut(&k) {
                    *n = n.saturating_sub(1);
                    if *n == 0 {
                        self.counts.remove(&k);
                    }
                }
                None
            }
            _ => None,
        }
    }

    /// The apps with a window on screen.
    #[must_use]
    pub fn windows(&self) -> BTreeSet<String> {
        self.counts.keys().cloned().collect()
    }
}

/// Turns `swaymsg -m`'s output, one line at a time, into events: each is a JSON
/// object, printed on one line or (pretty) over many, ending with a line `}`.
#[derive(Debug, Default)]
pub struct Framer {
    buf: String,
}

impl Framer {
    /// The next line of output: the event it completes, if any.
    pub fn push(&mut self, line: &str) -> Option<Value> {
        self.buf.push_str(line);
        self.buf.push('\n');
        if !line.trim_end().ends_with('}') {
            return None;
        }
        let ev = serde_json::from_str(&self.buf).ok()?; // not whole yet: an inner object closed
        self.buf.clear();
        Some(ev)
    }
}

/// Follows sway's window events for as long as hostd runs: places each new
/// window and tells `host` which apps have one. Starts again when sway does.
pub async fn follow<U: Units>(host: Arc<Host<U>>) {
    let mut last = None;
    loop {
        if let Err(e) = session(&host).await
            && let Some(e) = news(&mut last, &e)
        {
            eprintln!("hostd: sway windows: {e}");
        }
        tokio::time::sleep(Duration::from_secs(2)).await;
    }
}

/// `problem` if it is not the one said last (sway not running yet is said once, not every 2 s).
fn news<'a>(last: &mut Option<String>, problem: &'a str) -> Option<&'a str> {
    if last.as_deref() == Some(problem) {
        return None;
    }
    *last = Some(problem.to_string());
    Some(problem)
}

async fn session<U: Units>(host: &Host<U>) -> Result<(), String> {
    if !crate::sys::sway_running() {
        return Err("sway is not running yet".into());
    }
    let mut child = crate::sys::swaymsg_command(&["-t", "subscribe", "-m", "[\"window\"]"])
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::null())
        .kill_on_drop(true)
        .spawn()
        .map_err(|e| format!("swaymsg: {e}"))?;
    let tree = crate::sys::sway_json(&["-t", "get_tree"]).await?;
    let mut placer = Placer::seed(&tree);
    host.set_windows(placer.windows()).await;
    let tv_of = |outputs: &Value| {
        let names: Vec<&str> = outputs
            .as_array()
            .into_iter()
            .flatten()
            .filter(|o| o["active"] == true)
            .filter_map(|o| o["name"].as_str())
            .collect();
        tv(&names).map(String::from)
    };
    let out = child.stdout.take().ok_or("swaymsg: no output")?;
    let mut lines = BufReader::new(out).lines();
    let mut framer = Framer::default();
    while let Some(line) = lines.next_line().await.map_err(|e| format!("swaymsg: {e}"))? {
        let Some(ev) = framer.push(&line) else { continue };
        if ev["change"] == "new" {
            // Asked as each window comes: apps and screens change while hostd runs.
            placer.known = host.window_keys().await;
            placer.tv = crate::sys::sway_json(&["-t", "get_outputs"]).await.ok().as_ref().and_then(tv_of);
        }
        if let Some(cmd) = placer.on_event(&ev)
            && let Err(e) = crate::sys::sway_command(&cmd).await
        {
            eprintln!("hostd: sway windows: {e}");
        }
        host.set_windows(placer.windows()).await;
    }
    Err("sway closed the event stream".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// A placer that knows these apps' windows (as the catalog names them).
    fn placer(known: &[&str]) -> Placer {
        Placer { known: known.iter().map(|k| (*k).to_lowercase()).collect(), ..Placer::default() }
    }

    fn new(id: i64, app_id: &str, class: &str) -> Value {
        json!({"change": "new", "container": {"id": id, "app_id": app_id, "window_properties": {"class": class}}})
    }

    #[test]
    fn the_first_window_of_an_app_gets_its_workspace_and_the_front() {
        let mut p = placer(&["steam_app_1372110"]);
        let cmd = p.on_event(&new(21, "", "steam_app_1372110")).expect("placed");
        assert_eq!(
            cmd,
            "[con_id=21] move container to workspace \"hostd:steam_app_1372110\"; workspace \"hostd:steam_app_1372110\"; [con_id=21] fullscreen enable"
        );
        assert_eq!(p.windows(), BTreeSet::from(["steam_app_1372110".to_string()]));
    }

    #[test]
    fn its_later_windows_join_it_without_taking_the_front() {
        let mut p = placer(&["steam"]);
        p.on_event(&new(20, "", "steam"));
        let cmd = p.on_event(&new(22, "", "Steam")).expect("placed");
        assert_eq!(cmd, "[con_id=22] move container to workspace \"hostd:steam\"", "no switch, no full screen");
    }

    #[test]
    fn an_app_is_gone_with_its_last_window() {
        let mut p = placer(&["org.chromium.Chromium"]);
        p.on_event(&new(1, "org.chromium.Chromium", ""));
        p.on_event(&new(2, "org.chromium.Chromium", ""));
        let close = |id| json!({"change": "close", "container": {"id": id, "app_id": "org.chromium.Chromium"}});
        p.on_event(&close(1));
        assert_eq!(p.windows().len(), 1);
        p.on_event(&close(2));
        assert!(p.windows().is_empty());
        let again = p.on_event(&new(3, "org.chromium.Chromium", "")).expect("placed");
        assert!(again.contains("fullscreen enable"), "a new first window comes to the front again");
    }

    #[test]
    fn other_events_and_windows_without_a_name_are_left_alone() {
        let mut p = placer(&["x"]);
        assert_eq!(p.on_event(&json!({"change": "focus", "container": {"id": 1, "app_id": "x"}})), None);
        assert_eq!(p.on_event(&new(2, "", "")), None);
        assert!(p.windows().is_empty());
    }

    #[test]
    fn a_window_of_no_known_app_is_left_to_sway() {
        // The laptop panel's mirror of the TV (wl-mirror), a terminal opened by hand.
        let mut p = placer(&["chromium"]);
        assert_eq!(p.on_event(&new(5, "at.yrlf.wl_mirror", "")), None);
        assert!(p.windows().contains("at.yrlf.wl_mirror"), "still counted: it is on screen");
    }

    #[test]
    fn an_apps_workspace_goes_to_the_tv() {
        let mut p = placer(&["chromium"]);
        p.tv = Some("HDMI-A-1".into());
        let cmd = p.on_event(&new(7, "chromium", "")).expect("placed");
        assert_eq!(
            cmd,
            "[con_id=7] move container to workspace \"hostd:chromium\"; workspace \"hostd:chromium\"; move workspace to output \"HDMI-A-1\"; [con_id=7] fullscreen enable"
        );
    }

    #[test]
    fn the_tv_is_the_screen_that_is_not_the_laptops_own() {
        assert_eq!(tv(&["eDP-1", "HDMI-A-1"]), Some("HDMI-A-1"));
        assert_eq!(tv(&["eDP-1"]), Some("eDP-1"));
        assert_eq!(tv(&[]), None);
    }

    #[test]
    fn windows_already_there_are_counted_not_moved() {
        let tree = json!({"nodes": [{"nodes": [
            {"pid": 1, "app_id": "org.chromium.Chromium", "nodes": []},
            {"nodes": [], "floating_nodes": [{"pid": 2, "app_id": null, "window_properties": {"class": "steam_app_1"}}]}
        ]}]});
        let p = Placer::seed(&tree);
        assert_eq!(p.windows(), BTreeSet::from(["org.chromium.chromium".to_string(), "steam_app_1".to_string()]));
    }

    #[test]
    fn events_spread_over_lines_are_read_whole() {
        // swaymsg -m prints each event as pretty JSON, over many lines.
        let mut f = Framer::default();
        let mut got = Vec::new();
        for line in [
            "{",
            "  \"change\": \"new\",",
            "  \"container\": {",
            "    \"id\": 6",
            "  }",
            "}",
            "{ \"change\": \"close\" }",
        ] {
            got.extend(f.push(line));
        }
        assert_eq!(got, [json!({"change": "new", "container": {"id": 6}}), json!({"change": "close"})]);
    }

    #[test]
    fn a_problem_is_said_once_until_it_changes() {
        let mut last = None;
        assert!(news(&mut last, "no sway").is_some());
        assert!(news(&mut last, "no sway").is_none(), "said already");
        assert!(news(&mut last, "sway closed").is_some());
    }

    #[test]
    fn workspace_names_are_safe() {
        assert_eq!(workspace("a b\"c"), "hostd:a_b_c");
    }
}
