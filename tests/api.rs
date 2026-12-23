//! The API end to end over a fake systemd: what the shell and hostctl see.
#![allow(clippy::unused_async_trait_impl)] // the fake implements an async trait

use axum::body::Body;
use axum::http::{Request, StatusCode};
use hostd::catalog::Dirs;
use hostd::gpu::Job;
use hostd::host::{self, GpuProbe, Host};
use hostd::units::{Error, UnitState, Units};
use http_body_util::BodyExt;
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::path::Path;
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tower::ServiceExt;

#[derive(Default, Clone)]
struct FakeUnits {
    /// Units that fail the moment they start (a launcher that dies).
    dies: Arc<Mutex<Vec<String>>>,
    states: Arc<Mutex<BTreeMap<String, UnitState>>>,
    log: Arc<Mutex<Vec<String>>>,
}

impl FakeUnits {
    fn log(&self) -> Vec<String> {
        self.log.lock().expect("lock").clone()
    }
    fn set(&self, unit: &str, s: Option<UnitState>) {
        let mut m = self.states.lock().expect("lock");
        match s {
            Some(s) => m.insert(unit.into(), s),
            None => m.remove(unit),
        };
    }
}

impl Units for FakeUnits {
    async fn start_transient(&self, unit: &str, _d: &str, exec: &[String], stop: &[String]) -> Result<(), Error> {
        self.log.lock().expect("lock").push(format!("transient {unit} {} | {}", exec.join(" "), stop.join(" ")));
        let dies = self.dies.lock().expect("lock").iter().any(|d| d == unit);
        self.set(unit, Some(if dies { UnitState::Failed } else { UnitState::Running }));
        Ok(())
    }
    async fn start(&self, unit: &str) -> Result<(), Error> {
        self.log.lock().expect("lock").push(format!("start {unit}"));
        self.set(unit, Some(UnitState::Running));
        Ok(())
    }
    async fn stop(&self, unit: &str) -> Result<(), Error> {
        self.log.lock().expect("lock").push(format!("stop {unit}"));
        self.set(unit, None);
        Ok(())
    }
    async fn restart(&self, unit: &str) -> Result<(), Error> {
        self.log.lock().expect("lock").push(format!("restart {unit}"));
        Ok(())
    }
    async fn states(&self, units: &[String]) -> Result<BTreeMap<String, UnitState>, Error> {
        // As systemd's ListUnitsByPatterns: a pattern may hold one `*`.
        let m = self.states.lock().expect("lock");
        let matches = |pat: &str, name: &str| match pat.split_once('*') {
            Some((a, b)) => name.starts_with(a) && name.ends_with(b) && name.len() >= a.len() + b.len(),
            None => pat == name,
        };
        Ok(m.iter().filter(|(n, _)| units.iter().any(|u| matches(u, n))).map(|(n, s)| (n.clone(), *s)).collect())
    }
    async fn reload_unit(&self, unit: &str) -> Result<(), Error> {
        self.log.lock().expect("lock").push(format!("reload {unit}"));
        Ok(())
    }
    async fn reload(&self) -> Result<(), Error> {
        self.log.lock().expect("lock").push("reload".into());
        Ok(())
    }
}

fn put(root: &Path, rel: &str, text: &str) {
    let p = root.join(rel);
    std::fs::create_dir_all(p.parent().expect("parent")).expect("mkdir");
    std::fs::write(p, text).expect("write");
}

struct World {
    _tmp: tempfile::TempDir,
    root: std::path::PathBuf,
    units: FakeUnits,
    jobs: Arc<Mutex<Vec<Job>>>,
    host: Arc<Host<FakeUnits>>,
}

async fn world() -> World {
    let tmp = tempfile::tempdir().expect("tmp");
    let root = tmp.path().to_path_buf();
    put(&root, "apps/org.chromium.Chromium.desktop", "[Desktop Entry]\nName=Chromium\nExec=chromium %U\n");
    put(
        &root,
        "apps/com.valvesoftware.Steam.desktop",
        "[Desktop Entry]\nName=Steam (desktop)\nExec=flatpak run com.valvesoftware.Steam\n",
    );
    put(
        &root,
        "hostd/com.valvesoftware.Steam.desktop",
        "[Desktop Entry]\nName=Steam\nExec=flatpak run com.valvesoftware.Steam -gamepadui\nCategories=Game;\nX-Hostd-Gpu=none\nX-Hostd-Stop=flatpak run com.valvesoftware.Steam -shutdown\n",
    );
    put(
        &root,
        "var/app/com.valvesoftware.Steam/.local/share/applications/Portal 2.desktop",
        "[Desktop Entry]\nName=Portal 2\nExec=steam steam://rungameid/620\n",
    );
    put(&root, "quadlet/lab/lab.container", "[Unit]\nDescription=Lab\nX-Hostd-Gpu=compute\n[Container]\nImage=x\n");
    put(&root, "quadlet/lab/Caddyfile", "lab.core.lan {\n\ttls internal\n\treverse_proxy 127.0.0.1:8888\n}\n");
    let dirs = Dirs {
        overrides: root.join("hostd"),
        applications: vec![root.join("apps")],
        sandboxes: root.join("var/app"),
        quadlet: root.join("quadlet"),
    };
    let units = FakeUnits::default();
    let jobs: Arc<Mutex<Vec<Job>>> = Arc::default();
    let j = jobs.clone();
    let gpu: GpuProbe = Arc::new(move || {
        let v = j.lock().expect("lock").clone();
        Box::pin(async move { v })
    });
    let host = Arc::new(Host::new(units.clone(), dirs, gpu));
    host.rescan().await;
    World { _tmp: tmp, root, units, jobs, host }
}

async fn call(w: &World, method: &str, path: &str) -> (StatusCode, Value) {
    let req = Request::builder().method(method).uri(path).body(Body::empty()).expect("request");
    let res = hostd::api::router(w.host.clone()).oneshot(req).await.expect("answer");
    let status = res.status();
    let bytes = res.into_body().collect().await.expect("body").to_bytes();
    (status, serde_json::from_slice(&bytes).unwrap_or(Value::Null))
}

fn ids(v: &Value, key: &str) -> Vec<String> {
    v.as_array()
        .expect("array")
        .iter()
        .map(|a| a.pointer(key).and_then(Value::as_str).unwrap_or("").to_string())
        .collect()
}

#[tokio::test]
async fn lists_apps_in_the_shells_shape() {
    let w = world().await;
    let (s, apps) = call(&w, "GET", "/v1/apps").await;
    assert_eq!(s, StatusCode::OK);
    assert_eq!(ids(&apps, "/spec/id"), ["com.valvesoftware.Steam", "lab", "org.chromium.Chromium", "steam-portal-2"]);
    let game = &apps[3]["spec"];
    assert_eq!(game["under"], "com.valvesoftware.Steam");
    assert_eq!(game["folder"], "Games/Steam");
    assert_eq!(game["surface"], "window");
    assert_eq!(apps[1]["spec"]["surface"], "background");
    assert_eq!(
        w.units.log(),
        ["reload", "reload hostd-caddy.service"],
        "new Quadlet files and Caddyfile: both reloaded once"
    );
}

#[tokio::test]
async fn open_close_restart_through_systemd() {
    let w = world().await;
    let mut events = w.host.subscribe();
    let (s, _) = call(&w, "POST", "/v1/apps/org.chromium.Chromium/open").await;
    assert_eq!(s, StatusCode::OK);
    assert_eq!(events.recv().await.expect("event"), "instance.changed");
    let (_, inst) = call(&w, "GET", "/v1/instances").await;
    assert_eq!(
        inst,
        json!([{"id": "org.chromium.Chromium", "app": "org.chromium.Chromium", "name": "Chromium",
        "surface": "window", "state": "running", "unit": "hostd-org.chromium.Chromium.service"}])
    );

    call(&w, "POST", "/v1/apps/lab/open").await;
    call(&w, "POST", "/v1/instances/lab/restart").await;
    call(&w, "POST", "/v1/instances/org.chromium.Chromium/close").await;
    assert_eq!(
        w.units.log()[2..],
        [
            "transient hostd-org.chromium.Chromium.service chromium | ".to_string(),
            "start lab.service".into(),
            "restart lab.service".into(),
            "stop hostd-org.chromium.Chromium.service".into(),
        ]
    );
    let (_, inst) = call(&w, "GET", "/v1/instances").await;
    assert_eq!(ids(&inst, "/id"), ["lab"]);
}

#[tokio::test]
async fn a_game_starts_its_launcher_first_in_big_picture() {
    let w = world().await;
    let (s, _) = call(&w, "POST", "/v1/apps/steam-portal-2/open").await;
    assert_eq!(s, StatusCode::OK);
    assert_eq!(w.units.log()[2..], [
        "transient hostd-com.valvesoftware.Steam.service flatpak run com.valvesoftware.Steam -gamepadui | flatpak run com.valvesoftware.Steam -shutdown".to_string(),
        "transient hostd-steam-portal-2.service flatpak run --command=steam com.valvesoftware.Steam steam://rungameid/620 | ".into(),
    ]);
}

#[tokio::test]
async fn jobs_win_over_games() {
    let w = world().await;
    w.jobs.lock().expect("lock").push(Job { name: "python3".into(), unit: None });
    let (s, body) = call(&w, "POST", "/v1/apps/steam-portal-2/open").await;
    assert_eq!(s, StatusCode::CONFLICT);
    assert_eq!(body["error"], json!({"code": "gpu_busy", "message": "GPU busy: python3"}));
    assert_eq!(w.units.log().len(), 2, "nothing started");
    let (s, _) = call(&w, "POST", "/v1/apps/com.valvesoftware.Steam/open").await;
    assert_eq!(s, StatusCode::OK, "Steam itself is X-Hostd-Gpu=none");
}

#[tokio::test]
async fn errors_are_json() {
    let w = world().await;
    let (s, body) = call(&w, "POST", "/v1/apps/nope/open").await;
    assert_eq!((s, body["error"]["code"].as_str()), (StatusCode::NOT_FOUND, Some("not_found")));
    let (s, body) = call(&w, "GET", "/v1/nope").await;
    assert_eq!((s, body["error"]["code"].as_str()), (StatusCode::NOT_FOUND, Some("not_found")));
    let (s, _) = call(&w, "POST", "/v1/instances/lab/dance").await;
    assert_eq!(s, StatusCode::NOT_FOUND);
}

#[tokio::test]
async fn bad_files_are_listed_as_problems() {
    let w = world().await;
    put(&w.root, "apps/typo.desktop", "[Desktop Entry]\nName=T\nExec=t\nX-Hostd-Gpuu=game\n");
    w.host.rescan().await;
    let (_, p) = call(&w, "GET", "/v1/apps/problems").await;
    assert!(p[0]["reason"].as_str().expect("reason").contains("X-Hostd-Gpuu"));
}

/// v1's menu lost the refresh for an app added while a panel was open. Here the
/// event that tells the shell must come within a second of the file appearing.
#[tokio::test]
async fn a_new_app_file_is_announced_within_a_second() {
    let w = world().await;
    let mut events = w.host.subscribe();
    let poke = Arc::new(tokio::sync::Notify::new());
    let follower = tokio::spawn(host::follow(w.host.clone(), poke.clone()));
    tokio::time::sleep(Duration::from_millis(100)).await;
    put(&w.root, "apps/new.desktop", "[Desktop Entry]\nName=New\nExec=new\n");
    let ev = tokio::time::timeout(Duration::from_secs(1), async {
        loop {
            let e = events.recv().await.expect("event");
            if e == "app.changed" {
                return e;
            }
        }
    })
    .await;
    assert_eq!(ev.as_deref(), Ok("app.changed"));
    let (_, apps) = call(&w, "GET", "/v1/apps").await;
    assert!(ids(&apps, "/spec/id").contains(&"new".to_string()));

    // A unit that changes on its own (an app quit) is picked up when systemd signals.
    w.units.set("lab.service", Some(UnitState::Failed));
    poke.notify_one();
    let ev = tokio::time::timeout(Duration::from_secs(1), events.recv()).await;
    assert_eq!(ev.ok().and_then(Result::ok).as_deref(), Some("instance.changed"));
    follower.abort();
}

/// A service's own status page reaches the menu through hostd, unchanged.
#[tokio::test]
async fn a_service_status_page_is_passed_through() {
    let w = world().await;
    let server = tokio::net::TcpListener::bind("127.0.0.1:0").await.expect("bind");
    let port = server.local_addr().expect("addr").port();
    tokio::spawn(async move {
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        let (mut s, _) = server.accept().await.expect("accept");
        let mut buf = [0u8; 1024];
        let _ = s.read(&mut buf).await;
        let body = r#"{"title":"Lab","sections":[]}"#;
        let _ =
            s.write_all(format!("HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{body}").as_bytes()).await;
    });
    put(
        &w.root,
        "quadlet/lab/lab.container",
        &format!("[Unit]\nDescription=Lab\nX-Hostd-Status=http://127.0.0.1:{port}/status\n[Container]\nImage=x\n"),
    );
    w.host.rescan().await;
    let (_, apps) = call(&w, "GET", "/v1/apps").await;
    assert_eq!(apps[1]["spec"]["status"]["url"], format!("http://127.0.0.1:{port}/status"));
    let (s, page) = call(&w, "GET", "/v1/catalog/lab/status").await;
    assert_eq!((s, page), (StatusCode::OK, json!({"title": "Lab", "sections": []})));
    let (s, _) = call(&w, "GET", "/v1/catalog/org.chromium.Chromium/status").await;
    assert_eq!(s, StatusCode::NOT_FOUND);
}

/// Editing an app's Caddyfile reloads Caddy; nothing else does.
#[tokio::test]
async fn caddy_is_reloaded_only_when_a_site_changes() {
    let w = world().await;
    put(&w.root, "apps/other.desktop", "[Desktop Entry]\nName=O\nExec=o\n");
    w.host.rescan().await;
    assert_eq!(w.units.log().iter().filter(|l| l.contains("caddy")).count(), 1);
    put(&w.root, "quadlet/lab/Caddyfile", "lab.core.lan {\n\ttls internal\n\treverse_proxy 127.0.0.1:9999\n}\n");
    w.host.rescan().await;
    assert_eq!(w.units.log().iter().filter(|l| l.contains("caddy")).count(), 2);
}

#[tokio::test]
async fn version_and_an_empty_action_log() {
    let w = world().await;
    let (s, v) = call(&w, "GET", "/v1/version").await;
    assert_eq!((s, v["version"].as_str()), (StatusCode::OK, Some(env!("CARGO_PKG_VERSION"))));
    let (_, log) = call(&w, "GET", "/v1/actions").await;
    assert_eq!(log, json!([]));
}

#[tokio::test]
async fn a_bad_action_is_a_json_error() {
    let w = world().await;
    let req = Request::builder()
        .method("POST")
        .uri("/v1/actions")
        .header("content-type", "application/json")
        .body(Body::from(r#"{"type": "nope", "args": {}}"#))
        .expect("request");
    let res = hostd::api::router(w.host.clone()).oneshot(req).await.expect("answer");
    assert_eq!(res.status(), StatusCode::BAD_REQUEST);
    let body: Value = serde_json::from_slice(&res.into_body().collect().await.expect("body").to_bytes()).expect("json");
    assert_eq!(body["error"]["message"], "unknown action \"nope\"");
}

#[tokio::test]
async fn opening_a_running_window_app_does_not_start_it_twice() {
    let w = world().await;
    call(&w, "POST", "/v1/apps/org.chromium.Chromium/open").await;
    let before = w.units.log().len();
    call(&w, "POST", "/v1/apps/org.chromium.Chromium/open").await; // brings it forward (no sway here: an error)
    assert_eq!(w.units.log().len(), before, "no second unit");
}

/// A resident engine (a service marked X-Hostd-Gpu=none) holds the card all the time: it is not a job.
#[tokio::test]
async fn a_resident_engine_does_not_block_games_but_other_jobs_do() {
    let w = world().await;
    put(&w.root, "quadlet/engine/engine.container", "[Unit]\nDescription=Engine\n[Container]\nImage=x\n");
    w.host.rescan().await;
    w.jobs.lock().expect("lock").push(Job { name: "python3.12".into(), unit: Some("engine.service".into()) });
    let (s, _) = call(&w, "POST", "/v1/apps/steam-portal-2/open").await;
    assert_eq!(s, StatusCode::OK, "the engine's own process is ignored");
    call(&w, "POST", "/v1/instances/steam-portal-2/close").await;
    w.jobs.lock().expect("lock").push(Job { name: "train.py".into(), unit: None });
    let (s, body) = call(&w, "POST", "/v1/apps/steam-portal-2/open").await;
    assert_eq!((s, body["error"]["message"].as_str()), (StatusCode::CONFLICT, Some("GPU busy: train.py")));
    // a job inside a service marked compute blocks too
    w.jobs.lock().expect("lock").clear();
    w.jobs.lock().expect("lock").push(Job { name: "kernel".into(), unit: Some("lab.service".into()) });
    let (s, _) = call(&w, "POST", "/v1/apps/steam-portal-2/open").await;
    assert_eq!(s, StatusCode::CONFLICT);
}

/// v1's failure on core: the launcher died, and the game was started anyway (Steam in its desktop window).
#[tokio::test]
async fn a_game_is_not_started_when_its_launcher_does_not_come_up() {
    let w = world().await;
    w.units.dies.lock().expect("lock").push("hostd-com.valvesoftware.Steam.service".into());
    let (s, body) = call(&w, "POST", "/v1/apps/steam-portal-2/open").await;
    assert_eq!(s, StatusCode::BAD_GATEWAY);
    assert_eq!(body["error"]["message"], "Steam did not start, so Portal 2 was not started");
    assert!(
        !w.units.log().iter().any(|l| l.contains("hostd-steam-portal-2.service")),
        "the game must not be started: {:?}",
        w.units.log()
    );
}

/// A Flatpak leaves hostd's unit for a scope of its own (`app-flatpak-<id>-<n>.scope`):
/// it is still running, and it is listed.
#[tokio::test]
async fn a_flatpak_in_its_own_scope_is_running() {
    let w = world().await;
    w.units.set("app-flatpak-com.valvesoftware.Steam-412504405.scope", Some(UnitState::Running));
    w.host.refresh().await;
    let (_, list) = call(&w, "GET", "/v1/instances").await;
    let steam = list.as_array().expect("list").iter().find(|i| i["id"] == "com.valvesoftware.Steam").cloned();
    assert_eq!(steam.map(|i| i["state"].clone()), Some(json!("running")), "{list}");
}

/// A Steam game has no unit of its own (it runs in Steam's): its window says it runs.
#[tokio::test]
async fn a_game_with_a_window_is_running_and_not_started_again() {
    let w = world().await;
    w.host.set_windows(["steam_app_620".to_string()].into_iter().collect()).await;
    let (_, list) = call(&w, "GET", "/v1/instances").await;
    let game = list.as_array().expect("list").iter().find(|i| i["id"] == "steam-portal-2").cloned();
    assert_eq!(game.map(|i| i["state"].clone()), Some(json!("running")), "{list}");
    let before = w.units.log().len();
    call(&w, "POST", "/v1/apps/steam-portal-2/open").await; // brings it forward (no sway here: an error)
    assert_eq!(w.units.log().len(), before, "not started twice");
}

/// Closing a game that runs in its launcher (no unit of its own) closes its
/// window; it is not a no-op that answers "done". (No sway here: the error names it.)
#[tokio::test]
async fn closing_a_game_closes_its_window() {
    let w = world().await;
    w.host.set_windows(["steam_app_620".to_string()].into_iter().collect()).await;
    let (status, body) = call(&w, "POST", "/v1/instances/steam-portal-2/close").await;
    assert_ne!(status, StatusCode::OK, "nothing was closed, yet it said done: {body}");
    assert!(body.to_string().contains("swaymsg"), "{body}");
    assert!(!w.units.log().iter().any(|l| l.contains("com.valvesoftware.Steam")), "Steam is left alone");
}

/// A window app can be a Quadlet container (`X-Hostd-Surface=window`): it is a
/// window, it starts and stops as its Quadlet unit (no transient unit around it),
/// and its window is known by `X-Hostd-Window`.
#[tokio::test]
async fn a_quadlet_container_can_be_a_window_app() {
    let w = world().await;
    put(
        &w.root,
        "quadlet/web/web.container",
        "[Unit]\nDescription=Web\nX-Hostd-Surface=window\nX-Hostd-Window=chromium\nX-Hostd-Folder=Internet\n[Container]\nImage=x\n",
    );
    let before = w.units.log().len();
    w.host.rescan().await;
    assert_eq!(w.units.log()[before..], ["reload"], "a new Quadlet file, window app or not: systemd makes its unit");
    let (_, apps) = call(&w, "GET", "/v1/apps").await;
    let web = apps.as_array().expect("list").iter().find(|a| a["name"] == "web").cloned().expect("listed");
    assert_eq!((web["spec"]["surface"].clone(), web["spec"]["folder"].clone()), (json!("window"), json!("Internet")));
    call(&w, "POST", "/v1/apps/web/open").await;
    assert_eq!(w.units.log().last().map(String::as_str), Some("start web.service"));
    call(&w, "POST", "/v1/instances/web/close").await;
    assert_eq!(w.units.log().last().map(String::as_str), Some("stop web.service"));
    w.host.set_windows(["chromium".to_string()].into_iter().collect()).await;
    let (_, list) = call(&w, "GET", "/v1/instances").await;
    assert!(list.to_string().contains("\"id\":\"web\""), "its window says it runs: {list}");
}

#[tokio::test]
async fn the_network_is_told_and_only_a_change_is_an_event() {
    use hostd::net::{Link, Network};
    let w = world().await;
    let (status, v) = call(&w, "GET", "/v1/network").await;
    assert_eq!((status, &v["link"], &v["internet"]), (StatusCode::OK, &json!("none"), &Value::Null));
    let mut events = w.host.subscribe();
    let wifi = Network { link: Link::Wifi, signal: Some(80), internet: Some(true), ..Network::default() };
    w.host.set_network(wifi.clone()).await;
    assert_eq!(events.try_recv().as_deref(), Ok("network.changed"));
    w.host.set_network(Network { signal: Some(55), ..wifi }).await;
    assert!(events.try_recv().is_err(), "a signal that moves is no event");
    let (_, v) = call(&w, "GET", "/v1/network").await;
    assert_eq!((&v["link"], &v["signal"], &v["internet"]), (&json!("wifi"), &json!(55), &json!(true)));
}
