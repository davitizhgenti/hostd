//! Connects: the catalog and systemd's unit states → one model the API serves,
//! with the two rules nothing else enforces: "jobs win" on the GPU, and an
//! app's `requires` started first.

use crate::catalog::{self, App, Catalog, Dirs, Gpu, Surface};
use crate::gpu::Job;
use crate::net::Network;
use crate::units::{UnitState, Units};
use futures_util::future::BoxFuture;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc;
use std::time::Duration;
use tokio::sync::{RwLock, broadcast};

/// hostd's Caddy, reloaded when an app's Caddyfile changes.
pub const CADDY: &str = "hostd-caddy.service";

/// Lists the compute jobs on the GPU (real: `gpu::compute_jobs`).
pub type GpuProbe = Arc<dyn Fn() -> BoxFuture<'static, Vec<Job>> + Send + Sync>;

/// Why an action was not done.
#[derive(Debug, PartialEq, Eq, thiserror::Error)]
pub enum Error {
    /// No such app.
    #[error("no app {0:?}")]
    NotFound(String),
    /// The GPU rule refused it.
    #[error("GPU busy: {0}")]
    GpuBusy(String),
    /// systemd or a tool failed.
    #[error("{0}")]
    Failed(String),
}

impl Error {
    /// The API error code.
    #[must_use]
    pub fn code(&self) -> &'static str {
        match self {
            Self::NotFound(_) => "not_found",
            Self::GpuBusy(_) => "gpu_busy",
            Self::Failed(_) => "failed",
        }
    }
}

/// hostd's state: what can run, what runs, and the event stream.
pub struct Host<U: Units> {
    units: U,
    dirs: Dirs,
    gpu: GpuProbe,
    catalog: RwLock<Catalog>,
    states: RwLock<BTreeMap<String, UnitState>>,
    /// The windows on screen, by app ID or class, lower case (`windows::follow`).
    windows: RwLock<BTreeSet<String>>,
    secrets: RwLock<BTreeMap<String, String>>,
    network: RwLock<Network>,
    events: broadcast::Sender<String>,
}

impl<U: Units> Host<U> {
    /// A host over `units`, reading apps from `dirs`.
    pub fn new(units: U, dirs: Dirs, gpu: GpuProbe) -> Self {
        Self {
            units,
            dirs,
            gpu,
            catalog: RwLock::default(),
            states: RwLock::default(),
            windows: RwLock::default(),
            secrets: RwLock::default(),
            network: RwLock::default(),
            events: broadcast::channel(64).0,
        }
    }

    /// Events (`app.changed`, `instance.changed`, ...) as they happen.
    pub fn subscribe(&self) -> broadcast::Receiver<String> {
        self.events.subscribe()
    }

    /// Sends an event to every subscriber.
    pub fn emit(&self, kind: &str) {
        let _ = self.events.send(kind.to_string());
    }

    /// The directories apps are read from.
    pub fn dirs(&self) -> &Dirs {
        &self.dirs
    }

    /// Reads the catalog again; reloads systemd when Quadlet files changed.
    pub async fn rescan(&self) {
        let dirs = self.dirs.clone();
        let fresh = tokio::task::spawn_blocking(move || catalog::scan(&dirs)).await.unwrap_or_default();
        let services = |c: &Catalog| c.apps.values().filter(|a| a.exec.is_empty()).cloned().collect::<Vec<_>>(); // Quadlet's, of any surface
        let (changed, quadlet_changed) = {
            let old = self.catalog.read().await;
            (*old != fresh, services(&old) != services(&fresh))
        };
        if !changed {
            return;
        }
        if quadlet_changed {
            let _ = self.units.reload().await;
        }
        if self.catalog.read().await.caddy != fresh.caddy {
            let _ = self.units.reload_unit(CADDY).await; // not installed or not running: nothing to reload
        }
        let mut shown = BTreeMap::new();
        for name in fresh.apps.values().flat_map(|a| &a.shown_secrets) {
            // Made when the file is first seen, so it exists before systemd starts the service at boot.
            let _ = crate::secrets::ensure(name).await;
            if let Some(v) = crate::secrets::show(name).await {
                shown.insert(name.clone(), v);
            }
        }
        *self.secrets.write().await = shown;
        *self.catalog.write().await = fresh;
        self.emit("app.changed");
        self.refresh().await;
    }

    /// The windows of the window apps hostd knows (app IDs or classes, lower case).
    pub async fn window_keys(&self) -> BTreeSet<String> {
        let cat = self.catalog.read().await;
        cat.apps
            .values()
            .filter(|a| a.surface == Surface::Window && !a.window.is_empty())
            .map(|a| a.window.to_lowercase())
            .collect()
    }

    /// The windows on screen changed (app IDs or classes): an event if that changes what runs.
    pub async fn set_windows(&self, windows: BTreeSet<String>) {
        let mut now = self.windows.write().await;
        if *now != windows {
            *now = windows;
            drop(now);
            self.emit("instance.changed");
        }
    }

    /// The connection, as last seen (`net::follow`).
    pub async fn network(&self) -> Network {
        self.network.read().await.clone()
    }

    /// The connection was looked at: an event if it is another, or the internet came or went.
    pub async fn set_network(&self, now: Network) {
        let changed = !now.same(&*self.network.read().await);
        *self.network.write().await = now;
        if changed {
            self.emit("network.changed");
        }
    }

    /// Reads the units' states (a Flatpak's own scopes too); an event if they changed.
    pub async fn refresh(&self) {
        let units: Vec<String> = self
            .catalog
            .read()
            .await
            .apps
            .values()
            .flat_map(|a| std::iter::once(a.unit.clone()).chain(a.flatpak.as_deref().map(scopes)))
            .collect();
        let Ok(fresh) = self.units.states(&units).await else {
            return;
        };
        let mut states = self.states.write().await;
        if *states != fresh {
            *states = fresh;
            drop(states);
            self.emit("instance.changed");
        }
    }

    async fn app(&self, id: &str) -> Result<App, Error> {
        self.catalog.read().await.apps.get(id).cloned().ok_or_else(|| Error::NotFound(id.into()))
    }

    async fn state(&self, app: &App) -> Option<UnitState> {
        state_of(app, &*self.states.read().await, &*self.windows.read().await)
    }

    /// Starts `id` (its `requires` first), or brings it to the front if it runs.
    pub async fn open(&self, id: &str) -> Result<(), Error> {
        let app = self.app(id).await?;
        if app.gpu == Gpu::Game
            && let Some(job) = self.blocking_job().await
        {
            return Err(Error::GpuBusy(job));
        }
        if app.surface == Surface::Window && self.state(&app).await == Some(UnitState::Running) {
            return crate::sys::focus(&app.window).await.map_err(Error::Failed);
        }
        for req in &app.requires {
            let r = self.app(req).await?;
            if self.state(&r).await != Some(UnitState::Running) {
                self.start(&r).await?;
                if !self.wait_running(&r).await {
                    // Starting the game anyway would bring its launcher up in the wrong mode (Steam's desktop window).
                    return Err(Error::Failed(format!("{} did not start, so {} was not started", r.name, app.name)));
                }
            }
        }
        self.start(&app).await
    }

    /// The first compute job that blocks a game: any, except the engines of services
    /// marked `X-Hostd-Gpu=none` (they hold the card all the time, and are not jobs).
    async fn blocking_job(&self) -> Option<String> {
        let jobs = (self.gpu)().await;
        let cat = self.catalog.read().await;
        jobs.into_iter()
            .find(|j| !cat.apps.values().any(|a| a.gpu == Gpu::None && j.unit.as_deref() == Some(a.unit.as_str())))
            .map(|j| j.name)
    }

    async fn start(&self, app: &App) -> Result<(), Error> {
        let res = if app.exec.is_empty() {
            self.units.start(&app.unit).await // a Quadlet unit: a service, or a window app in a container
        } else {
            self.units.start_transient(&app.unit, &app.name, &app.exec, &app.stop).await
        };
        res.map_err(|e| Error::Failed(e.to_string()))?;
        self.refresh().await;
        Ok(())
    }

    /// Waits up to five seconds for `app` to run; false if it failed or did not come up.
    async fn wait_running(&self, app: &App) -> bool {
        for _ in 0..50 {
            self.refresh().await;
            match self.state(app).await {
                Some(UnitState::Running) => return true,
                Some(UnitState::Failed) => return false,
                _ => tokio::time::sleep(Duration::from_millis(100)).await,
            }
        }
        false
    }

    /// Stops `id`'s instance, the way it runs: its unit (a window app's
    /// `X-Hostd-Stop` runs first); else, for a window app that left it, its
    /// `X-Hostd-Stop`, `flatpak kill`, or a request to its windows to close.
    /// A window app's windows still open after that are asked to close too.
    pub async fn close(&self, id: &str) -> Result<(), Error> {
        let app = self.app(id).await?;
        let own = self.states.read().await.get(&app.unit).copied();
        if app.surface == Surface::Background || own == Some(UnitState::Running) {
            self.units.stop(&app.unit).await.map_err(|e| Error::Failed(e.to_string()))?;
        } else if let Some((program, args)) = app.stop.split_first() {
            let args: Vec<&str> = args.iter().map(String::as_str).collect();
            crate::cmd::run(program, &args, None).await.map_err(Error::Failed)?;
        } else if let Some(flatpak) = &app.flatpak {
            crate::cmd::run("flatpak", &["kill", flatpak], None).await.map_err(Error::Failed)?;
        } else {
            crate::sys::close_windows(&app.window).await.map_err(Error::Failed)?;
            self.refresh().await;
            return Ok(());
        }
        if app.surface == Surface::Window && self.windows.read().await.contains(&app.window.to_lowercase()) {
            // A window it opened outside its unit is the app's too: closing the app closes it.
            let _ = crate::sys::close_windows(&app.window).await;
        }
        self.refresh().await;
        Ok(())
    }

    /// Restarts `id`'s instance.
    pub async fn restart(&self, id: &str) -> Result<(), Error> {
        let app = self.app(id).await?;
        self.units.restart(&app.unit).await.map_err(|e| Error::Failed(e.to_string()))?;
        self.refresh().await;
        Ok(())
    }

    /// Brings `id`'s window to the front.
    pub async fn switch(&self, id: &str) -> Result<(), Error> {
        let app = self.app(id).await?;
        crate::sys::focus(&app.window).await.map_err(Error::Failed)
    }

    /// `GET /v1/apps`: every app, with the values of its shown secrets.
    pub async fn apps_json(&self) -> Value {
        let cat = self.catalog.read().await;
        let secrets = self.secrets.read().await;
        let list: Vec<Value> = cat
            .apps
            .values()
            .map(|a| {
                let mut spec = serde_json::to_value(a).unwrap_or_default();
                spec["secrets"] = a.shown_secrets.iter().map(|n| json!({"name": n, "value": secrets.get(n)})).collect();
                json!({"kind": "app", "name": a.id, "spec": spec})
            })
            .collect();
        Value::Array(list)
    }

    /// `GET /v1/instances`: the apps whose unit is not inactive.
    pub async fn instances_json(&self) -> Value {
        let cat = self.catalog.read().await;
        let states = self.states.read().await;
        let windows = self.windows.read().await;
        let list: Vec<Value> = cat
            .apps
            .values()
            .filter_map(|a| {
                let s = state_of(a, &states, &windows)?;
                Some(json!({"id": a.id, "app": a.id, "name": a.name, "surface": a.surface, "state": s, "unit": a.unit}))
            })
            .collect();
        Value::Array(list)
    }

    /// `GET /v1/catalog/{id}/status`: the service's own status page, passed through.
    pub async fn status(&self, id: &str) -> Result<Value, Error> {
        let app = self.app(id).await?;
        let url = app.status.ok_or_else(|| Error::NotFound(format!("{id} has no status page")))?.url;
        let body = crate::cmd::http_get(&url).await.map_err(Error::Failed)?;
        serde_json::from_str(&body).map_err(|e| Error::Failed(format!("{url}: not JSON: {e}")))
    }

    /// The files the catalog could not use.
    pub async fn problems(&self) -> Value {
        serde_json::to_value(&self.catalog.read().await.problems).unwrap_or_default()
    }
}

/// The units a Flatpak runs in once it left hostd's (`flatpak run` makes one per instance).
fn scopes(flatpak: &str) -> String {
    format!("app-flatpak-{flatpak}-*.scope")
}

/// An app's state: its unit's; else running while a scope of its Flatpak or a
/// window of its class is (a Flatpak leaves hostd's unit; a Steam game has none).
fn state_of(app: &App, states: &BTreeMap<String, UnitState>, windows: &BTreeSet<String>) -> Option<UnitState> {
    let own = states.get(&app.unit).copied();
    if own == Some(UnitState::Running) || app.surface == Surface::Background {
        return own;
    }
    let scoped = app.flatpak.as_deref().is_some_and(|f| {
        let prefix = format!("app-flatpak-{f}-");
        states.iter().any(|(u, s)| {
            u.starts_with(&prefix)
                && std::path::Path::new(u).extension().is_some_and(|e| e == "scope")
                && *s == UnitState::Running
        })
    });
    let shown = !app.window.is_empty() && windows.contains(&app.window.to_lowercase());
    if scoped || shown { Some(UnitState::Running) } else { own }
}

/// Keeps `host` current: the catalog when its files change, the states when
/// `poke` is notified (systemd signalled something). Runs until dropped.
pub async fn follow<U: Units>(host: Arc<Host<U>>, poke: Arc<tokio::sync::Notify>) {
    let h = host.clone();
    tokio::spawn(async move {
        loop {
            poke.notified().await;
            tokio::time::sleep(Duration::from_millis(100)).await; // one refresh per burst
            h.refresh().await;
        }
    });
    let mut last = None;
    loop {
        let dirs = host.dirs().clone();
        let fp = tokio::task::spawn_blocking(move || catalog::fingerprint(&dirs)).await.ok();
        if fp != last {
            last = fp;
            host.rescan().await;
        }
        tokio::time::sleep(Duration::from_millis(500)).await;
    }
}
