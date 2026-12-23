//! Connects: systemd (it starts this as a user service) → the host model and
//! its API socket at `$XDG_RUNTIME_DIR/hostd.sock`.

use hostd::catalog::Dirs;
use hostd::host::{self, GpuProbe, Host};
use hostd::units::Systemd;
use std::os::unix::fs::PermissionsExt;
use std::path::PathBuf;
use std::sync::Arc;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let runtime = std::env::var_os("XDG_RUNTIME_DIR").ok_or("XDG_RUNTIME_DIR is not set")?;
    let socket =
        std::env::var_os("HOSTD_SOCKET").map_or_else(|| PathBuf::from(runtime).join("hostd.sock"), PathBuf::from);

    let systemd = Systemd::connect().await?;
    let poke = Arc::new(tokio::sync::Notify::new());
    let p = poke.clone();
    systemd.watch(move || p.notify_one()).await?;

    let gpu: GpuProbe = Arc::new(|| Box::pin(hostd::gpu::compute_jobs()));
    let host = Arc::new(Host::new(systemd, Dirs::from_env(), gpu));
    host.rescan().await;

    let _ = std::fs::remove_file(&socket);
    let listener = tokio::net::UnixListener::bind(&socket)?;
    std::fs::set_permissions(&socket, std::fs::Permissions::from_mode(0o600))?;

    tokio::spawn(host::follow(host.clone(), poke));
    tokio::spawn(hostd::windows::follow(host.clone()));
    tokio::spawn(hostd::net::follow(host.clone()));
    eprintln!("hostd {} on {}", env!("CARGO_PKG_VERSION"), socket.display());
    let app = hostd::api::router(host);
    let mut term = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())?;
    axum::serve(listener, app)
        .with_graceful_shutdown(async move {
            tokio::select! {
                _ = term.recv() => {}
                _ = tokio::signal::ctrl_c() => {}
            }
        })
        .await?;
    let _ = std::fs::remove_file(&socket);
    Ok(())
}
