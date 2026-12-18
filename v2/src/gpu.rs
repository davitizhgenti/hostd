//! Connects: NVIDIA's `nvidia-smi` (NVML) → the "jobs win" rule and the
//! video-memory line of the menu.
//!
//! A game is refused while a compute process (CUDA: training, a notebook
//! kernel) runs on the card. Graphics processes (the compositor, a game) do
//! not count. Without the tool (no NVIDIA card) nothing is refused.

use crate::cmd;

/// The compute processes on the card, by program name.
pub async fn compute_jobs() -> Vec<String> {
    cmd::run("nvidia-smi", &["--query-compute-apps=pid,process_name", "--format=csv,noheader"], None)
        .await
        .map_or_default(|out| parse_jobs(&out))
}

/// Video memory (used, total) in bytes, if there is an NVIDIA card.
pub async fn memory() -> Option<(u64, u64)> {
    let out = cmd::run("nvidia-smi", &["--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"], None)
        .await
        .ok()?;
    parse_memory(&out)
}

fn parse_jobs(out: &str) -> Vec<String> {
    out.lines()
        .filter_map(|l| l.split_once(','))
        .map(|(_, name)| name.trim().rsplit('/').next().unwrap_or_default().to_string())
        .filter(|n| !n.is_empty())
        .collect()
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
    fn jobs_by_program_name() {
        assert_eq!(parse_jobs("4321, /usr/bin/python3\n99, ollama\n"), ["python3", "ollama"]);
        assert_eq!(parse_jobs(""), Vec::<String>::new());
        assert_eq!(parse_jobs("No running processes found\n"), Vec::<String>::new());
    }

    #[test]
    fn memory_in_bytes() {
        assert_eq!(parse_memory("512, 4096\n"), Some((512 << 20, 4096 << 20)));
        assert_eq!(parse_memory("[N/A], 4096"), None);
    }
}
