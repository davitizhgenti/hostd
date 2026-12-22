//! Connects: desktop entries and Quadlet units on disk → one list of apps.
//!
//! Window apps are XDG desktop entries; services are Podman Quadlet
//! `.container` files. hostd only reads its own `X-Hostd-*` keys on top:
//!
//! | Key | In | Meaning |
//! | --- | --- | --- |
//! | `X-Hostd-Gpu` | both | `game`, `compute` or `none` (games default to `game`) |
//! | `X-Hostd-Folder` | both | Menu folder, e.g. `Games/Steam` |
//! | `X-Hostd-Stop` | desktop | Command that asks the app to quit (systemd `ExecStop`) |
//! | `X-Hostd-Secret` | Quadlet `[Unit]` | Podman secrets created (random) if missing, and shown in the menu |
//! | `X-Hostd-Icon` | Quadlet `[Unit]` | Icon name |
//! | `X-Hostd-Status` | Quadlet `[Unit]` | URL of the service's status page (JSON) for the menu |
//!
//! A `Caddyfile` beside a Quadlet file is that app's HTTPS site; hostd only
//! notices when one changes, so Caddy can be reloaded.
//!
//! Desktop entries a launcher writes inside its Flatpak sandbox (Steam's games
//! in `~/.var/app/<id>/.local/share/applications`) run inside that Flatpak and
//! are listed under it.

use crate::ini::{self, Ini};
use serde::Serialize;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::time::SystemTime;

/// Whether an app shows on the screen or runs in the background.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Surface {
    /// A desktop entry, started as a transient systemd unit.
    Window,
    /// A Quadlet container, started as its generated unit.
    Background,
}

/// What an app does with the NVIDIA card.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Gpu {
    /// Does not matter for the GPU rule.
    #[default]
    None,
    /// Refused while a compute job runs.
    Game,
    /// A job: wins over games.
    Compute,
}

/// One app of the catalog.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct App {
    /// Desktop file ID or Quadlet name.
    pub id: String,
    /// Shown name.
    pub name: String,
    /// Icon name or path.
    pub icon: String,
    /// Window or background.
    pub surface: Surface,
    /// Menu folder (`/`-separated); empty for the top.
    pub folder: String,
    /// The launcher this app is listed under (its Flatpak), if any.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub under: Option<String>,
    /// Apps started first.
    pub requires: Vec<String>,
    /// Whether other apps are listed under this one.
    pub launcher: bool,
    /// GPU class.
    pub gpu: Gpu,
    /// Window apps from a desktop entry: the command (run in a transient unit).
    /// Quadlet apps (services, and window apps in a container): empty, their unit is Quadlet's.
    #[serde(skip)]
    pub exec: Vec<String>,
    /// Window apps: the command that asks it to quit.
    #[serde(skip)]
    pub stop: Vec<String>,
    /// The systemd unit an instance runs in.
    pub unit: String,
    /// The window's Wayland app ID or X11 class (`StartupWMClass`; a Steam game's
    /// `steam_app_<id>`; else the ID).
    #[serde(skip)]
    pub window: String,
    /// Its Flatpak, when the entry runs one (`flatpak run <id>`): it leaves hostd's
    /// unit for a scope of its own, and `flatpak kill` closes it. Not a launcher's
    /// game (closing a game must not close Steam).
    #[serde(skip)]
    pub flatpak: Option<String>,
    /// Services: Podman secrets hostd creates (random) if missing and shows in the menu.
    #[serde(skip)]
    pub shown_secrets: Vec<String>,
    /// Services: the status page the menu shows (`{"url": ...}`).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub status: Option<Status>,
}

/// Where a service tells what it is doing.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Status {
    /// An `http://127.0.0.1:PORT/PATH` URL answering JSON.
    pub url: String,
}

/// Where the catalog looks. `Dirs::from_env` gives the real locations.
#[derive(Debug, Clone)]
pub struct Dirs {
    /// hostd's own desktop entries (`/usr/share/hostd/applications`): each takes
    /// the place of the app with its ID, and only of one that is installed.
    pub overrides: PathBuf,
    /// `applications` directories, highest precedence first.
    pub applications: Vec<PathBuf>,
    /// Root of Flatpak sandboxes (`~/.var/app`).
    pub sandboxes: PathBuf,
    /// Quadlet units (`~/.config/containers/systemd`).
    pub quadlet: PathBuf,
}

impl Dirs {
    /// The XDG and Podman locations for the current user, and hostd's own entries.
    #[must_use]
    pub fn from_env() -> Self {
        let home = PathBuf::from(std::env::var_os("HOME").unwrap_or_default());
        let env_dir = |k: &str, d: PathBuf| std::env::var_os(k).map_or(d, PathBuf::from);
        let data_home = env_dir("XDG_DATA_HOME", home.join(".local/share"));
        let config_home = env_dir("XDG_CONFIG_HOME", home.join(".config"));
        let data_dirs = std::env::var("XDG_DATA_DIRS").unwrap_or_else(|_| "/usr/local/share:/usr/share".into());
        let mut applications = vec![data_home.join("applications")];
        applications.push(data_home.join("flatpak/exports/share/applications"));
        applications.push(PathBuf::from("/var/lib/flatpak/exports/share/applications"));
        applications.extend(data_dirs.split(':').filter(|d| !d.is_empty()).map(|d| Path::new(d).join("applications")));
        applications.dedup();
        Dirs {
            overrides: PathBuf::from("/usr/share/hostd/applications"),
            applications,
            sandboxes: home.join(".var/app"),
            quadlet: config_home.join("containers/systemd"),
        }
    }

    /// Every directory scanned, for change detection.
    fn all(&self) -> Vec<PathBuf> {
        let mut v = self.applications.clone();
        v.push(self.overrides.clone());
        v.extend(sandbox_dirs(&self.sandboxes).into_iter().map(|(_, d)| d));
        v.extend(walk(&self.quadlet, "container").into_iter().filter_map(|p| p.parent().map(Path::to_path_buf)));
        v.push(self.quadlet.clone());
        v
    }
}

/// A file the catalog could not use, with why: listed, never fatal.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Problem {
    /// The file.
    pub file: PathBuf,
    /// What is wrong.
    pub reason: String,
}

/// The apps found, by ID, and the files that could not be used.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Catalog {
    /// Apps by ID.
    pub apps: BTreeMap<String, App>,
    /// Unusable files.
    pub problems: Vec<Problem>,
    /// The apps' Caddyfile snippets, concatenated: Caddy is reloaded when it changes.
    pub caddy: String,
}

/// A cheap fingerprint of the directories: changes when a file is added,
/// removed or edited.
#[must_use]
pub fn fingerprint(dirs: &Dirs) -> Vec<(PathBuf, Option<SystemTime>)> {
    let mut out = Vec::new();
    for d in dirs.all() {
        let Ok(rd) = std::fs::read_dir(&d) else {
            continue;
        };
        for e in rd.flatten() {
            out.push((e.path(), e.metadata().and_then(|m| m.modified()).ok()));
        }
    }
    out.sort();
    out
}

/// Reads every source.
#[must_use]
pub fn scan(dirs: &Dirs) -> Catalog {
    let mut cat = Catalog::default();
    for dir in &dirs.applications {
        for file in walk(dir, "desktop") {
            let id = desktop_id(dir, &file);
            if cat.apps.contains_key(&id) {
                continue; // a higher-precedence entry with this ID won
            }
            match read_desktop(&file, &id, None) {
                Ok(Some(app)) => {
                    cat.apps.insert(id, app);
                }
                Ok(None) => {
                    cat.apps.insert(id.clone(), hidden(&id)); // NoDisplay: hides lower entries too
                }
                Err(reason) => cat.problems.push(Problem { file, reason }),
            }
        }
    }
    for file in walk(&dirs.overrides, "desktop") {
        let id = desktop_id(&dirs.overrides, &file);
        if cat.apps.get(&id).is_none_or(|a| a.unit.is_empty()) {
            continue; // not installed (or hidden): nothing to take the place of
        }
        match read_desktop(&file, &id, None) {
            Ok(Some(app)) => {
                cat.apps.insert(id, app);
            }
            Ok(None) => {
                cat.apps.insert(id.clone(), hidden(&id));
            }
            Err(reason) => cat.problems.push(Problem { file, reason }),
        }
    }
    cat.apps.retain(|_, a| !a.unit.is_empty());
    for (flatpak, dir) in sandbox_dirs(&dirs.sandboxes) {
        let short = flatpak.rsplit('.').next().unwrap_or(&flatpak).to_lowercase();
        for file in walk(&dir, "desktop") {
            let id = format!("{short}-{}", slug(&desktop_id(&dir, &file)));
            match read_desktop(&file, &id, Some(&flatpak)) {
                Ok(Some(app)) => {
                    cat.apps.insert(id, app);
                }
                Ok(None) => {}
                Err(reason) => cat.problems.push(Problem { file, reason }),
            }
        }
    }
    for file in walk(&dirs.quadlet, "container") {
        match read_quadlet(&file) {
            Ok(app) => {
                cat.apps.insert(app.id.clone(), app);
            }
            Err(reason) => cat.problems.push(Problem { file, reason }),
        }
    }
    link_launchers(&mut cat.apps);
    for file in walk(&dirs.quadlet, "").into_iter().filter(|p| p.file_name().is_some_and(|n| n == "Caddyfile")) {
        cat.caddy += &std::fs::read_to_string(&file).unwrap_or_default();
    }
    cat
}

/// A launcher with apps under it heads its own folder with them.
fn link_launchers(apps: &mut BTreeMap<String, App>) {
    let parents: Vec<String> = apps.values().filter_map(|a| a.under.clone()).collect();
    for parent in parents {
        let Some(p) = apps.get_mut(&parent) else {
            continue;
        };
        p.launcher = true;
        if p.folder.is_empty() || p.folder == "Games" {
            p.folder = format!("Games/{}", p.name);
        }
        let folder = p.folder.clone();
        for a in apps.values_mut().filter(|a| a.under.as_deref() == Some(parent.as_str())) {
            if a.folder.is_empty() || a.folder == "Games" {
                a.folder.clone_from(&folder);
            }
        }
    }
    let ids: Vec<String> = apps.keys().cloned().collect();
    for a in apps.values_mut() {
        a.requires.retain(|r| ids.contains(r));
        if a.under.as_ref().is_some_and(|u| !ids.contains(u)) {
            a.under = None;
        }
    }
}

fn hidden(id: &str) -> App {
    App {
        id: id.into(),
        name: String::new(),
        icon: String::new(),
        surface: Surface::Window,
        folder: String::new(),
        under: None,
        requires: Vec::new(),
        launcher: false,
        gpu: Gpu::None,
        exec: Vec::new(),
        stop: Vec::new(),
        unit: String::new(),
        window: String::new(),
        flatpak: None,
        shown_secrets: Vec::new(),
        status: None,
    }
}

/// A desktop entry as an app; `Ok(None)` when it is not to be listed.
/// `sandbox`: the Flatpak whose sandbox it was found in.
fn read_desktop(file: &Path, id: &str, sandbox: Option<&str>) -> Result<Option<App>, String> {
    let text = std::fs::read_to_string(file).map_err(|e| e.to_string())?;
    let ini = Ini::parse(&text).map_err(|e| e.to_string())?;
    let s = "Desktop Entry";
    if !ini.has(s) {
        return Err("no [Desktop Entry] section".into());
    }
    check_keys(&ini, s, &["X-Hostd-Gpu", "X-Hostd-Folder", "X-Hostd-Stop"])?;
    let yes = |k| ini.get(s, k) == Some("true");
    if ini.get(s, "Type").unwrap_or("Application") != "Application"
        || yes("NoDisplay")
        || yes("Hidden")
        || yes("Terminal")
    {
        return Ok(None);
    }
    let Some(exec) = ini.get(s, "Exec") else {
        return Err("no Exec=".into());
    };
    let mut exec = ini::exec_args(exec);
    if exec.is_empty() {
        return Err("empty Exec=".into());
    }
    let flatpak = if sandbox.is_some() { None } else { flatpak_id(&exec) };
    let window =
        ini.get(s, "StartupWMClass").map(String::from).or_else(|| steam_window(&exec)).unwrap_or_else(|| id.into());
    if let Some(flatpak) = sandbox {
        let program = exec.remove(0);
        let mut cmd = vec!["flatpak".into(), "run".into(), format!("--command={program}"), flatpak.into()];
        cmd.append(&mut exec);
        exec = cmd;
    }
    let is_game = sandbox.is_some() || ini.get(s, "Categories").is_some_and(|c| c.split(';').any(|c| c == "Game"));
    let gpu = match ini.get(s, "X-Hostd-Gpu") {
        Some(v) => parse_gpu(v)?,
        None if is_game => Gpu::Game,
        None => Gpu::None,
    };
    let folder = ini.get(s, "X-Hostd-Folder").map_or_else(
        || {
            if is_game { "Games".into() } else { String::new() }
        },
        String::from,
    );
    Ok(Some(App {
        id: id.into(),
        name: ini.get(s, "Name").unwrap_or(id).into(),
        icon: ini.get(s, "Icon").unwrap_or_default().into(),
        surface: Surface::Window,
        folder,
        under: sandbox.map(String::from),
        requires: sandbox.map(String::from).into_iter().collect(),
        launcher: false,
        gpu,
        exec,
        stop: ini.get(s, "X-Hostd-Stop").map_or_default(ini::exec_args),
        unit: format!("hostd-{}.service", unit_escape(id)),
        window,
        flatpak,
        shown_secrets: Vec::new(),
        status: None,
    }))
}

/// `flatpak run [options] <id> ...` → the Flatpak's ID.
fn flatpak_id(exec: &[String]) -> Option<String> {
    let mut args = exec.iter();
    let program = args.next()?;
    if !(program == "flatpak" || program.ends_with("/flatpak")) || args.next().map(String::as_str) != Some("run") {
        return None;
    }
    args.find(|a| !a.starts_with('-')).cloned()
}

/// `steam steam://rungameid/<n>` → `steam_app_<n>`, the class Steam gives the game's window.
fn steam_window(exec: &[String]) -> Option<String> {
    exec.iter().find_map(|a| a.strip_prefix("steam://rungameid/")).map(|n| format!("steam_app_{n}"))
}

/// A Quadlet `.container` file: a background app, or with `X-Hostd-Surface=window`
/// a window app (its window known by `X-Hostd-Window`, else the file's name).
fn read_quadlet(file: &Path) -> Result<App, String> {
    let text = std::fs::read_to_string(file).map_err(|e| e.to_string())?;
    let ini = Ini::parse(&text).map_err(|e| e.to_string())?;
    check_keys(
        &ini,
        "Unit",
        &[
            "X-Hostd-Gpu",
            "X-Hostd-Folder",
            "X-Hostd-Secret",
            "X-Hostd-Icon",
            "X-Hostd-Status",
            "X-Hostd-Surface",
            "X-Hostd-Window",
        ],
    )?;
    let id = file.file_stem().and_then(|s| s.to_str()).ok_or("file name is not UTF-8")?.to_string();
    let unit = format!("{id}.service");
    let gpu = ini.get("Unit", "X-Hostd-Gpu").map_or(Ok(Gpu::None), parse_gpu)?;
    let surface = match ini.get("Unit", "X-Hostd-Surface") {
        None | Some("background") => Surface::Background,
        Some("window") => Surface::Window,
        Some(v) => return Err(format!("X-Hostd-Surface={v}: expected window or background")),
    };
    let window = match surface {
        Surface::Window => ini.get("Unit", "X-Hostd-Window").unwrap_or(&id).to_string(),
        Surface::Background => String::new(),
    };
    let words = |k| ini.get("Unit", k).unwrap_or_default().split_whitespace().map(String::from).collect::<Vec<_>>();
    Ok(App {
        name: ini.get("Unit", "Description").unwrap_or(&id).into(),
        icon: quadlet_icon(file, ini.get("Unit", "X-Hostd-Icon").unwrap_or_default()),
        surface,
        folder: ini.get("Unit", "X-Hostd-Folder").unwrap_or_default().into(),
        under: None,
        requires: Vec::new(),
        launcher: false,
        gpu,
        exec: Vec::new(),
        stop: Vec::new(),
        unit,
        window,
        flatpak: None,
        shown_secrets: words("X-Hostd-Secret"),
        status: ini.get("Unit", "X-Hostd-Status").map(|u| Status { url: u.into() }),
        id,
    })
}

/// `X-Hostd-Icon`: a file in the app's folder (its full path, for the menu), else
/// an icon name as it is.
fn quadlet_icon(container: &Path, icon: &str) -> String {
    let file = container.parent().map(|d| d.join(icon));
    match file {
        Some(f) if !icon.is_empty() && f.is_file() => f.to_string_lossy().into_owned(),
        _ => icon.into(),
    }
}

/// Unknown `X-Hostd-*` keys are typos: an error, not silently ignored.
fn check_keys(ini: &Ini, section: &str, known: &[&str]) -> Result<(), String> {
    match ini.keys_with(section, "X-Hostd-").find(|k| !known.contains(k)) {
        Some(k) => Err(format!("unknown key {k} (known: {})", known.join(", "))),
        None => Ok(()),
    }
}

fn parse_gpu(v: &str) -> Result<Gpu, String> {
    match v {
        "game" => Ok(Gpu::Game),
        "compute" => Ok(Gpu::Compute),
        "none" => Ok(Gpu::None),
        _ => Err(format!("X-Hostd-Gpu={v}: expected game, compute or none")),
    }
}

/// The desktop file ID of `file` under `dir` (subdirectories joined with `-`).
fn desktop_id(dir: &Path, file: &Path) -> String {
    let rel = file.strip_prefix(dir).unwrap_or(file).with_extension("");
    rel.components().map(|c| c.as_os_str().to_string_lossy()).collect::<Vec<_>>().join("-")
}

/// `Portal 2` → `portal-2`.
fn slug(s: &str) -> String {
    let mut out = String::new();
    for c in s.chars() {
        if c.is_ascii_alphanumeric() {
            out.push(c.to_ascii_lowercase());
        } else if !out.ends_with('-') {
            out.push('-');
        }
    }
    out.trim_matches('-').to_string()
}

/// Characters systemd allows in a unit name; others become `_`.
#[must_use]
pub fn unit_escape(id: &str) -> String {
    id.chars().map(|c| if c.is_ascii_alphanumeric() || ":-_.".contains(c) { c } else { '_' }).collect()
}

fn sandbox_dirs(root: &Path) -> Vec<(String, PathBuf)> {
    let Ok(rd) = std::fs::read_dir(root) else {
        return Vec::new();
    };
    let mut v: Vec<_> = rd
        .flatten()
        .filter_map(|e| {
            let dir = e.path().join(".local/share/applications");
            dir.is_dir().then(|| (e.file_name().to_string_lossy().into_owned(), dir))
        })
        .collect();
    v.sort();
    v
}

/// Files with extension `ext` under `dir`, recursively, sorted.
fn walk(dir: &Path, ext: &str) -> Vec<PathBuf> {
    let mut out = Vec::new();
    let mut stack = vec![dir.to_path_buf()];
    while let Some(d) = stack.pop() {
        let Ok(rd) = std::fs::read_dir(&d) else {
            continue;
        };
        for e in rd.flatten() {
            let p = e.path();
            if p.is_dir() {
                stack.push(p);
            } else if ext.is_empty() || p.extension().is_some_and(|x| x == ext) {
                out.push(p);
            }
        }
    }
    out.sort();
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn put(root: &Path, rel: &str, text: &str) {
        let p = root.join(rel);
        fs::create_dir_all(p.parent().expect("parent")).expect("mkdir");
        fs::write(p, text).expect("write");
    }

    fn dirs(root: &Path) -> Dirs {
        Dirs {
            overrides: root.join("hostd/applications"),
            applications: vec![root.join("share/applications")],
            sandboxes: root.join("var/app"),
            quadlet: root.join("containers/systemd"),
        }
    }

    #[test]
    fn hostds_own_entry_only_takes_the_place_of_one_that_exists() {
        let t = tempfile::tempdir().expect("tmp");
        let r = t.path();
        put(
            r,
            "hostd/applications/com.valvesoftware.Steam.desktop",
            "[Desktop Entry]\nName=Steam\nExec=flatpak run com.valvesoftware.Steam -gamepadui\n",
        );
        let cat = scan(&dirs(r));
        assert!(cat.apps.is_empty(), "Steam is not installed: no Steam in the menu: {:?}", cat.apps.keys());
        put(
            r,
            "share/applications/com.valvesoftware.Steam.desktop",
            "[Desktop Entry]\nName=Steam (desktop)\nExec=steam\n",
        );
        let cat = scan(&dirs(r));
        assert_eq!(cat.apps["com.valvesoftware.Steam"].name, "Steam", "installed: hostd's entry in its place");
    }

    #[test]
    fn an_app_folders_icon_file_is_found_next_to_its_container() {
        let t = tempfile::tempdir().expect("tmp");
        let r = t.path();
        put(
            r,
            "containers/systemd/chromium/chromium.container",
            "[Unit]\nX-Hostd-Surface=window\nX-Hostd-Icon=chromium.png\n[Container]\nImage=x\n",
        );
        put(r, "containers/systemd/chromium/chromium.png", "png");
        put(r, "containers/systemd/web/web.container", "[Unit]\nX-Hostd-Icon=server\n[Container]\nImage=x\n");
        let cat = scan(&dirs(r));
        let icon = &cat.apps["chromium"].icon;
        assert!(Path::new(icon).is_absolute() && icon.ends_with("chromium/chromium.png"), "{icon}");
        assert_eq!(cat.apps["web"].icon, "server", "a name that is no file stays a name");
    }

    #[test]
    fn desktop_quadlet_and_sandbox_apps() {
        let t = tempfile::tempdir().expect("tmp");
        let r = t.path();
        put(
            r,
            "share/applications/org.chromium.Chromium.desktop",
            "[Desktop Entry]\nName=Chromium\nExec=/usr/bin/flatpak run org.chromium.Chromium @@u %U @@\nIcon=org.chromium.Chromium\n",
        );
        put(
            r,
            "share/applications/com.valvesoftware.Steam.desktop",
            "[Desktop Entry]\nName=Steam (desktop)\nExec=steam\n",
        );
        put(
            r,
            "hostd/applications/com.valvesoftware.Steam.desktop",
            "[Desktop Entry]\nName=Steam\nExec=flatpak run com.valvesoftware.Steam -gamepadui\nCategories=Game;\nX-Hostd-Gpu=none\nX-Hostd-Stop=flatpak run com.valvesoftware.Steam -shutdown\n",
        );
        put(r, "share/applications/hidden.desktop", "[Desktop Entry]\nName=H\nExec=h\nNoDisplay=true\n");
        put(
            r,
            "var/app/com.valvesoftware.Steam/.local/share/applications/Portal 2.desktop",
            "[Desktop Entry]\nName=Portal 2\nExec=steam steam://rungameid/620\nIcon=steam_icon_620\n",
        );
        put(
            r,
            "containers/systemd/jupyter/jupyter.container",
            "[Unit]\nDescription=Jupyter\nX-Hostd-Secret=jupyter-token\nX-Hostd-Gpu=compute\n[Container]\nImage=x\nSecret=jupyter-token,type=env,target=JUPYTER_TOKEN\n",
        );
        let cat = scan(&dirs(r));
        assert!(cat.problems.is_empty(), "{:?}", cat.problems);
        assert_eq!(
            cat.apps.keys().collect::<Vec<_>>(),
            ["com.valvesoftware.Steam", "jupyter", "org.chromium.Chromium", "steam-portal-2"]
        );

        let chromium = &cat.apps["org.chromium.Chromium"];
        assert_eq!(chromium.exec, ["/usr/bin/flatpak", "run", "org.chromium.Chromium"]);
        assert_eq!(chromium.unit, "hostd-org.chromium.Chromium.service");

        let steam = &cat.apps["com.valvesoftware.Steam"];
        assert_eq!(steam.name, "Steam", "hostd's own entry wins");
        assert!(steam.exec.contains(&"-gamepadui".to_string()));
        assert_eq!((steam.gpu, steam.launcher, steam.folder.as_str()), (Gpu::None, true, "Games/Steam"));
        assert_eq!(steam.stop, ["flatpak", "run", "com.valvesoftware.Steam", "-shutdown"]);

        let game = &cat.apps["steam-portal-2"];
        assert_eq!(
            game.exec,
            ["flatpak", "run", "--command=steam", "com.valvesoftware.Steam", "steam://rungameid/620"]
        );
        assert_eq!(
            (game.gpu, game.under.as_deref(), game.folder.as_str()),
            (Gpu::Game, Some("com.valvesoftware.Steam"), "Games/Steam")
        );
        assert_eq!(game.requires, ["com.valvesoftware.Steam"]);
        assert_eq!(game.window, "steam_app_620", "a Steam game's window class");
        assert_eq!(game.flatpak, None, "a game is not its launcher's Flatpak: closing it must not kill Steam");
        assert_eq!(chromium.flatpak.as_deref(), Some("org.chromium.Chromium"));
        assert_eq!(steam.flatpak.as_deref(), Some("com.valvesoftware.Steam"));

        let jupyter = &cat.apps["jupyter"];
        assert_eq!(
            (jupyter.surface, jupyter.unit.as_str(), jupyter.gpu),
            (Surface::Background, "jupyter.service", Gpu::Compute)
        );
        assert_eq!(jupyter.shown_secrets, ["jupyter-token"]);
    }

    #[test]
    fn typos_and_broken_files_are_problems_not_failures() {
        let t = tempfile::tempdir().expect("tmp");
        let r = t.path();
        put(r, "share/applications/a.desktop", "[Desktop Entry]\nName=A\nExec=a\nX-Hostd-Gpuu=game\n");
        put(r, "share/applications/b.desktop", "garbage\n");
        put(r, "share/applications/c.desktop", "[Desktop Entry]\nName=C\nExec=c\nX-Hostd-Gpu=maybe\n");
        put(r, "share/applications/ok.desktop", "[Desktop Entry]\nName=Ok\nExec=ok\n");
        let cat = scan(&dirs(r));
        assert_eq!(cat.apps.keys().collect::<Vec<_>>(), ["ok"]);
        assert_eq!(cat.problems.len(), 3);
        assert!(cat.problems.iter().any(|p| p.reason.contains("X-Hostd-Gpuu")));
    }

    #[test]
    fn fingerprint_changes_when_a_file_is_added() {
        let t = tempfile::tempdir().expect("tmp");
        let d = dirs(t.path());
        put(t.path(), "share/applications/a.desktop", "[Desktop Entry]\nName=A\nExec=a\n");
        let before = fingerprint(&d);
        put(t.path(), "share/applications/b.desktop", "[Desktop Entry]\nName=B\nExec=b\n");
        assert_ne!(before, fingerprint(&d));
    }

    #[test]
    fn names() {
        assert_eq!(slug("Portal 2"), "portal-2");
        assert_eq!(slug("JoJo's: All-Star!"), "jojo-s-all-star");
        assert_eq!(unit_escape("a b/c"), "a_b_c");
    }
}
