//! Connects: the catalog and systemd's unit states → one model the API serves,
//! with the two rules nothing else enforces: "jobs win" on the GPU, and an
//! app's `requires` started first.

use crate::catalog::{self, App, Catalog, Dirs, Gpu, Surface};
use crate::gpu::Job;
use crate::units::{UnitState, Units};
use futures_util::future::BoxFuture;
use serde_json::{Value, json};
use std::collections::BTreeMap;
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
    secrets: RwLock<BTreeMap<String, String>>,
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
            secrets: RwLock::default(),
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
        let services =
            |c: &Catalog| c.apps.values().filter(|a| a.surface == Surface::Background).cloned().collect::<Vec<_>>();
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

    /// Reads the units' states; an event if they changed.
    pub async fn refresh(&self) {
        let units: Vec<String> = self.catalog.read().await.apps.values().map(|a| a.unit.clone()).collect();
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
        self.states.read().await.get(&app.unit).copied()
    }

    /// Starts `id` (its `requires` first), or brings it to the front if it runs.
    pub async fn open(&self, id: &str) -> Result<(), Error> {
        let app = self.app(id).await?;
        if app.gpu == Gpu::Game
            && let Some(job) = self.blocking_job().await
        {
            return Err(Error::GpuBusy(job));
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
        if app.surface == Surface::Window && self.state(&app).await == Some(UnitState::Running) {
            return crate::sys::focus(&app.window).await.map_err(Error::Failed);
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
        let res = match app.surface {
            Surface::Window => self.units.start_transient(&app.unit, &app.name, &app.exec, &app.stop).await,
            Surface::Background => self.units.start(&app.unit).await,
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

    /// Stops `id`'s instance (a window app's `X-Hostd-Stop` runs first).
    pub async fn close(&self, id: &str) -> Result<(), Error> {
        let app = self.app(id).await?;
        self.units.stop(&app.unit).await.map_err(|e| Error::Failed(e.to_string()))?;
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
        let list: Vec<Value> = cat
            .apps
            .values()
            .filter_map(|a| {
                let s = states.get(&a.unit)?;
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
