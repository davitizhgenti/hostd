//! Connects: hostd → the user's systemd manager (D-Bus).
//!
//! Every instance is a systemd unit: a transient unit for a window app, the
//! Quadlet-generated unit for a service. systemd restarts, logs and orders
//! them; hostd only starts, stops and reads their state.

use futures_util::StreamExt;
use std::collections::BTreeMap;
use std::future::Future;
use zbus::zvariant::{OwnedObjectPath, Value};

/// A unit's state, as the menu shows it. Inactive units are not listed.
#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize)]
#[serde(rename_all = "lowercase")]
pub enum UnitState {
    /// `activating`.
    Starting,
    /// `active` or `reloading`.
    Running,
    /// `deactivating`.
    Stopping,
    /// `failed`.
    Failed,
}

impl UnitState {
    /// From systemd's `ActiveState`; `None` for inactive or unknown.
    #[must_use]
    pub fn from_active(s: &str) -> Option<Self> {
        match s {
            "activating" => Some(Self::Starting),
            "active" | "reloading" => Some(Self::Running),
            "deactivating" => Some(Self::Stopping),
            "failed" => Some(Self::Failed),
            _ => None,
        }
    }
}

/// A D-Bus call that failed.
#[derive(Debug, thiserror::Error)]
#[error("systemd: {0}")]
pub struct Error(String);

impl From<zbus::Error> for Error {
    fn from(e: zbus::Error) -> Self {
        Self(e.to_string())
    }
}

/// What hostd asks of systemd. A trait so the rest is tested without it.
pub trait Units: Send + Sync + 'static {
    /// Starts `exec` as transient unit `unit`; `stop` becomes its `ExecStop`.
    fn start_transient(
        &self,
        unit: &str,
        description: &str,
        exec: &[String],
        stop: &[String],
    ) -> impl Future<Output = Result<(), Error>> + Send;
    /// Starts an existing unit (a Quadlet service).
    fn start(&self, unit: &str) -> impl Future<Output = Result<(), Error>> + Send;
    /// Stops a unit.
    fn stop(&self, unit: &str) -> impl Future<Output = Result<(), Error>> + Send;
    /// Restarts a unit.
    fn restart(&self, unit: &str) -> impl Future<Output = Result<(), Error>> + Send;
    /// The states of the listed units that are not inactive.
    fn states(&self, units: &[String]) -> impl Future<Output = Result<BTreeMap<String, UnitState>, Error>> + Send;
    /// `systemctl --user daemon-reload`: Quadlet files become units.
    fn reload(&self) -> impl Future<Output = Result<(), Error>> + Send;
    /// Reloads a running unit's configuration (`ExecReload`).
    fn reload_unit(&self, unit: &str) -> impl Future<Output = Result<(), Error>> + Send;
}

#[zbus::proxy(
    interface = "org.freedesktop.systemd1.Manager",
    default_service = "org.freedesktop.systemd1",
    default_path = "/org/freedesktop/systemd1"
)]
trait Manager {
    fn start_unit(&self, name: &str, mode: &str) -> zbus::Result<OwnedObjectPath>;
    fn stop_unit(&self, name: &str, mode: &str) -> zbus::Result<OwnedObjectPath>;
    fn restart_unit(&self, name: &str, mode: &str) -> zbus::Result<OwnedObjectPath>;
    fn reset_failed_unit(&self, name: &str) -> zbus::Result<()>;
    fn reload_unit(&self, name: &str, mode: &str) -> zbus::Result<OwnedObjectPath>;
    #[allow(clippy::type_complexity)]
    fn start_transient_unit(
        &self,
        name: &str,
        mode: &str,
        properties: &[(&str, Value<'_>)],
        aux: &[(&str, &[(&str, Value<'_>)])],
    ) -> zbus::Result<OwnedObjectPath>;
    #[allow(clippy::type_complexity)]
    fn list_units_by_patterns(
        &self,
        states: &[&str],
        patterns: &[&str],
    ) -> zbus::Result<
        Vec<(String, String, String, String, String, String, OwnedObjectPath, u32, String, OwnedObjectPath)>,
    >;
    fn reload(&self) -> zbus::Result<()>;
    fn subscribe(&self) -> zbus::Result<()>;
}

/// The user's systemd manager.
#[derive(Clone)]
pub struct Systemd {
    conn: zbus::Connection,
}

impl Systemd {
    /// Connects to the session bus, where the user's manager is.
    pub async fn connect() -> Result<Self, Error> {
        Ok(Self { conn: zbus::Connection::session().await? })
    }

    async fn manager(&self) -> Result<ManagerProxy<'_>, Error> {
        Ok(ManagerProxy::new(&self.conn).await?)
    }

    /// Calls `changed` (debounced by the caller) whenever systemd signals
    /// anything: a unit started, stopped, failed or appeared.
    pub async fn watch(&self, changed: impl Fn() + Send + 'static) -> Result<(), Error> {
        self.manager().await?.subscribe().await?;
        let rule = zbus::MatchRule::builder()
            .msg_type(zbus::message::Type::Signal)
            .sender("org.freedesktop.systemd1")?
            .build();
        let mut stream = zbus::MessageStream::for_match_rule(rule, &self.conn, Some(64)).await?;
        tokio::spawn(async move {
            while stream.next().await.is_some() {
                changed();
            }
        });
        Ok(())
    }
}

/// A window app's transient unit: its command, its stop command, and gone once
/// it ends, even with an error (an app closed by a signal often exits non-zero:
/// it is closed, not failed).
fn transient_properties<'a>(description: &'a str, exec: &[String], stop: &[String]) -> Vec<(&'static str, Value<'a>)> {
    let cmd = |argv: &[String]| Value::from(vec![(argv[0].clone(), argv.to_vec(), false)]);
    let mut props = vec![
        ("Description", Value::from(description)),
        ("ExecStart", cmd(exec)),
        ("CollectMode", Value::from("inactive-or-failed")),
    ];
    if !stop.is_empty() {
        props.push(("ExecStop", cmd(stop)));
    }
    props
}

impl Units for Systemd {
    async fn start_transient(
        &self,
        unit: &str,
        description: &str,
        exec: &[String],
        stop: &[String],
    ) -> Result<(), Error> {
        let m = self.manager().await?;
        let _ = m.reset_failed_unit(unit).await; // a failed unit of that name blocks the start
        m.start_transient_unit(unit, "replace", &transient_properties(description, exec, stop), &[]).await?;
        Ok(())
    }

    async fn start(&self, unit: &str) -> Result<(), Error> {
        let m = self.manager().await?;
        let _ = m.reset_failed_unit(unit).await;
        m.start_unit(unit, "replace").await?;
        Ok(())
    }

    async fn stop(&self, unit: &str) -> Result<(), Error> {
        self.manager().await?.stop_unit(unit, "replace").await?;
        Ok(())
    }

    async fn restart(&self, unit: &str) -> Result<(), Error> {
        self.manager().await?.restart_unit(unit, "replace").await?;
        Ok(())
    }

    async fn states(&self, units: &[String]) -> Result<BTreeMap<String, UnitState>, Error> {
        if units.is_empty() {
            return Ok(BTreeMap::new());
        }
        let patterns: Vec<&str> = units.iter().map(String::as_str).collect();
        let list = self.manager().await?.list_units_by_patterns(&[], &patterns).await?;
        Ok(list.into_iter().filter_map(|u| UnitState::from_active(&u.3).map(|s| (u.0, s))).collect())
    }

    async fn reload(&self) -> Result<(), Error> {
        self.manager().await?.reload().await?;
        Ok(())
    }

    async fn reload_unit(&self, unit: &str) -> Result<(), Error> {
        self.manager().await?.reload_unit(unit, "replace").await?;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_closed_app_leaves_no_failed_unit_behind() {
        let exec = ["foot".to_string()];
        let props = transient_properties("Foot", &exec, &[]);
        let collect = props.iter().find(|(k, _)| *k == "CollectMode").map(|(_, v)| v.to_string());
        assert_eq!(collect.as_deref(), Some("\"inactive-or-failed\""));
        assert!(!props.iter().any(|(k, _)| *k == "ExecStop"), "no stop command: none set");
    }

    #[test]
    fn active_states() {
        assert_eq!(UnitState::from_active("active"), Some(UnitState::Running));
        assert_eq!(UnitState::from_active("failed"), Some(UnitState::Failed));
        assert_eq!(UnitState::from_active("inactive"), None);
    }
}
