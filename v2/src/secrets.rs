//! Connects: a Quadlet unit's `Secret=` / `X-Hostd-Secret` → Podman's secret
//! store, and a secret's value → the menu.
//!
//! A secret a service needs is created with a random value the first time it
//! starts; it is never overwritten.

use crate::cmd;

/// Creates `name` with 24 random bytes (hex) unless it exists.
pub async fn ensure(name: &str) -> Result<(), String> {
    if cmd::run("podman", &["secret", "exists", name], None).await.is_ok() {
        return Ok(());
    }
    let value = random_hex(24)?;
    cmd::run("podman", &["secret", "create", name, "-"], Some(value.as_bytes())).await.map(|_| ())
}

/// The value of `name`, if it exists.
pub async fn show(name: &str) -> Option<String> {
    cmd::run("podman", &["secret", "inspect", "--showsecret", "--format", "{{.SecretData}}", name], None)
        .await
        .ok()
        .map(|s| s.trim().to_string())
}

fn random_hex(bytes: usize) -> Result<String, String> {
    use std::io::Read;
    let mut buf = vec![0u8; bytes];
    std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut buf)).map_err(|e| e.to_string())?;
    Ok(buf.iter().fold(String::new(), |mut s, b| {
        use std::fmt::Write;
        let _ = write!(s, "{b:02x}");
        s
    }))
}

#[cfg(test)]
mod tests {
    #[test]
    fn random_values_differ_and_have_the_length() {
        let a = super::random_hex(24).expect("urandom");
        let b = super::random_hex(24).expect("urandom");
        assert_eq!(a.len(), 48);
        assert_ne!(a, b);
    }
}
