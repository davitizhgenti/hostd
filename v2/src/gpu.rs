//! Connects: NVIDIA's `nvidia-smi` (NVML) → the "jobs win" rule and the
//! video-memory line of the menu.
//!
//! A game is refused while a compute process (CUDA: training, a notebook
//! kernel) runs on the card. Graphics processes (the compositor, a game) do
//! not count, nor do those of a service marked `X-Hostd-Gpu=none` (a resident
//! engine). Without the tool (no NVIDIA card) nothing is refused.

use crate::cmd;

/// A pure-compute process on the card (CUDA work: type `C` in `nvidia-smi pmon`; the
/// compositor and games are graphics, `G` or `C+G`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Job {
    /// The program's name.
    pub name: String,
    /// The systemd unit it runs in (a container's service), if it is in one.
    pub unit: Option<String>,
}

/// The compute processes on the card now.
pub async fn compute_jobs() -> Vec<Job> {
    let Ok(out) = cmd::run("nvidia-smi", &["pmon", "-c", "1", "-s", "u"], None).await else { return Vec::new() };
    parse_pmon(&out)
        .into_iter()
        .map(|(pid, name)| Job {
            name,
            unit: std::fs::read_to_string(format!("/proc/{pid}/cgroup")).ok().and_then(|c| unit_of(&c)),
        })
        .collect()
}

/// Video memory (used, total) in bytes, if there is an NVIDIA card.
pub async fn memory() -> Option<(u64, u64)> {
    let out = cmd::run("nvidia-smi", &["--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"], None)
        .await
        .ok()?;
    parse_memory(&out)
}

/// (pid, command) of every process of type `C` in `nvidia-smi pmon` output.
fn parse_pmon(out: &str) -> Vec<(u32, String)> {
    out.lines()
        .filter(|l| !l.trim_start().starts_with('#'))
        .filter_map(|l| {
            let f: Vec<&str> = l.split_whitespace().collect();
            (f.len() >= 10 && f[2] == "C").then(|| Some((f[1].parse().ok()?, f[9..].join(" "))))?
        })
        .collect()
}

/// The innermost `*.service` of a cgroup path (`.../app.slice/jupyter.service/libpod-...`).
fn unit_of(cgroup: &str) -> Option<String> {
    let path = cgroup.lines().last()?.rsplit(':').next()?;
    path.split('/').rfind(|c| c.ends_with(".service") && !c.starts_with("user@")).map(String::from)
}

fn parse_memory(out: &str) -> Option<(u64, u64)> {
    let (used, total) = out.lines().next()?.split_once(',')?;
    let mib = |s: &str| s.trim().parse::<u64>().ok().map(|n| n << 20);
    Some((mib(used)?, mib(total)?))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_pure_compute_counts() {
        let out = "# gpu pid type sm mem enc dec jpg ofa command\n# Idx # C/G % % % % % % name\n\
                   0 1133 C+G 5 3 - - - - sway\n0 3420 G 12 9 - - - - python3\n0 3919 C - - - - - - python3.12\n";
        assert_eq!(parse_pmon(out), [(3919, "python3.12".to_string())]);
        assert_eq!(parse_pmon(""), Vec::<(u32, String)>::new());
        assert_eq!(parse_pmon("No devices were found\n"), Vec::<(u32, String)>::new());
    }

    #[test]
    fn the_unit_a_process_runs_in() {
        let c =
            "0::/user.slice/user-1000.slice/user@1000.service/app.slice/opportunity-worker.service/libpod-payload-ab\n";
        assert_eq!(unit_of(c).as_deref(), Some("opportunity-worker.service"));
        assert_eq!(unit_of("0::/user.slice/user-1000.slice/session-1.scope\n"), None);
        assert_eq!(
            unit_of("0::/user.slice/user-1000.slice/user@1000.service/app.slice/hostd-steam.service\n").as_deref(),
            Some("hostd-steam.service")
        );
        assert_eq!(unit_of(""), None);
    }

    #[test]
    fn memory_in_bytes() {
        assert_eq!(parse_memory("512, 4096\n"), Some((512 << 20, 4096 << 20)));
        assert_eq!(parse_memory("[N/A], 4096"), None);
    }
}
