//! Connects: the kernel's route to the internet (`ip`, `/sys/class/net`,
//! `/proc/net/wireless`) and a page that answers everyone → the menu's
//! connection sign.
//!
//! A cable or Wi-Fi being connected does not say the internet answers, so both
//! are told: the link, and whether Debian's connectivity page (the one
//! `NetworkManager` asks) could be read.

use crate::cmd;
use crate::host::Host;
use crate::units::Units;
use serde::Serialize;
use serde_json::Value;
use std::path::Path;
use std::sync::Arc;
use std::time::{Duration, Instant};

const PAGE: &str = "http://network-test.debian.org:80/nm";
const ANSWER: &str = "NetworkManager is online";
/// How often the link is looked at, and the internet while it does not answer.
const LOOK: Duration = Duration::from_secs(5);
/// How often the internet is asked while it answers.
const ASK: Duration = Duration::from_secs(60);
/// This many times without an answer in a row is "no internet": one can be lost.
const MISSES: u8 = 2;

/// What the machine reaches the internet through.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Link {
    /// No route: no cable, no Wi-Fi.
    #[default]
    None,
    /// A cable.
    Cable,
    /// Wi-Fi.
    Wifi,
}

/// `GET /v1/network`.
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
pub struct Network {
    /// Cable, Wi-Fi or none.
    pub link: Link,
    /// The interface (`eno1`).
    pub device: String,
    /// This machine's address on it.
    pub address: String,
    /// The Wi-Fi signal, in percent.
    pub signal: Option<u8>,
    /// Whether the internet answers; `None` until that is known.
    pub internet: Option<bool>,
}

impl Network {
    /// Whether it is the same connection, however strong the signal is now.
    #[must_use]
    pub fn same(&self, other: &Self) -> bool {
        Self { signal: None, ..self.clone() } == Self { signal: None, ..other.clone() }
    }
}

/// The interface and address of `ip -j route get`.
fn route(out: &str) -> Option<(String, String)> {
    let v: Value = serde_json::from_str(out).ok()?;
    let s = |k: &str| v[0][k].as_str().map(String::from);
    Some((s("dev")?, s("prefsrc").unwrap_or_default()))
}

/// `device`'s signal in `/proc/net/wireless` (a link quality, of 70), in percent.
fn signal(table: &str, device: &str) -> Option<u8> {
    let line = table.lines().find_map(|l| l.trim_start().strip_prefix(device)?.strip_prefix(':'))?;
    let quality: u16 = line.split_whitespace().nth(1)?.trim_end_matches('.').parse().ok()?;
    u8::try_from(quality.min(70) * 100 / 70).ok()
}

/// The link now; `internet` is not known yet.
async fn look() -> Network {
    // Sends nothing: the kernel says which way it would go.
    let out = cmd::run("ip", &["-j", "route", "get", "1.1.1.1"], None).await.unwrap_or_default();
    let Some((device, address)) = route(&out) else {
        return Network::default();
    };
    let wifi = Path::new("/sys/class/net").join(&device).join("wireless").exists();
    let table = if wifi { std::fs::read_to_string("/proc/net/wireless").unwrap_or_default() } else { String::new() };
    let link = if wifi { Link::Wifi } else { Link::Cable };
    Network { link, signal: signal(&table, &device), device, address, internet: None }
}

/// Whether the internet answers, from what it said before and how many times in a row it did not now.
fn verdict(link: Link, before: Option<bool>, misses: u8) -> Option<bool> {
    match misses {
        _ if link == Link::None => Some(false),
        0 => Some(true),
        n if n >= MISSES => Some(false),
        _ => before,
    }
}

/// Keeps `host`'s network current. Runs until dropped.
pub async fn follow<U: Units>(host: Arc<Host<U>>) {
    let (mut misses, mut asked) = (0u8, None::<Instant>);
    loop {
        let before = host.network().await;
        let mut now = look().await;
        let moved = (now.link, &now.device, &now.address) != (before.link, &before.device, &before.address);
        if now.link != Link::None && (moved || misses > 0 || asked.is_none_or(|t| t.elapsed() >= ASK)) {
            let answered = cmd::http_get(PAGE).await.is_ok_and(|b| b.starts_with(ANSWER));
            misses = if answered { 0 } else { misses.saturating_add(1) };
            asked = Some(Instant::now());
        }
        now.internet = verdict(now.link, before.internet, misses);
        host.set_network(now).await;
        tokio::time::sleep(LOOK).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_route_names_the_interface_and_address() {
        let out = r#"[{"dst":"1.1.1.1","gateway":"192.168.1.1","dev":"eno1","prefsrc":"192.168.1.29","flags":[]}]"#;
        assert_eq!(route(out), Some(("eno1".into(), "192.168.1.29".into())));
        assert_eq!(route(""), None, "no route: ip fails and says nothing");
        assert_eq!(route("[]"), None);
    }

    #[test]
    fn the_signal_is_a_percentage() {
        let table = "Inter-| sta-|   Quality        |\n face | tus | link level noise |\n\
                     wlp2s0: 0000   57.  -53.  -256        0      0      0      0     12        0\n";
        assert_eq!(signal(table, "wlp2s0"), Some(81));
        assert_eq!(signal(table, "wlp2"), None);
        assert_eq!(signal("", "wlp2s0"), None);
    }

    #[test]
    fn one_lost_answer_is_not_a_lost_connection() {
        assert_eq!(verdict(Link::Wifi, None, 0), Some(true));
        assert_eq!(verdict(Link::Wifi, Some(true), 1), Some(true));
        assert_eq!(verdict(Link::Wifi, None, 1), None, "at boot nothing is said too early");
        assert_eq!(verdict(Link::Wifi, Some(true), 2), Some(false));
        assert_eq!(verdict(Link::Cable, Some(false), 0), Some(true));
        assert_eq!(verdict(Link::None, Some(true), 0), Some(false), "no link is known at once");
    }

    #[test]
    fn a_signal_that_moves_is_the_same_connection() {
        let a = Network { link: Link::Wifi, signal: Some(80), ..Network::default() };
        assert!(a.same(&Network { signal: Some(60), ..a.clone() }));
        assert!(!a.same(&Network { internet: Some(true), ..a.clone() }));
    }
}
