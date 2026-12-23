//! Connects: hostd → the standard command-line tools it delegates to.

use tokio::io::AsyncWriteExt;
use tokio::process::Command;

/// Runs `program args`, feeding `stdin` if given; stdout on success, the
/// tool's own message on failure.
pub async fn run(program: &str, args: &[&str], stdin: Option<&[u8]>) -> Result<String, String> {
    let mut cmd = Command::new(program);
    cmd.args(args)
        .stdin(if stdin.is_some() { std::process::Stdio::piped() } else { std::process::Stdio::null() })
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::piped())
        .kill_on_drop(true);
    let mut child = cmd.spawn().map_err(|e| format!("{program}: {e}"))?;
    if let (Some(data), Some(mut pipe)) = (stdin, child.stdin.take()) {
        pipe.write_all(data).await.map_err(|e| format!("{program}: {e}"))?;
    }
    let out = tokio::time::timeout(std::time::Duration::from_secs(10), child.wait_with_output())
        .await
        .map_err(|_| format!("{program}: no answer in 10 s"))?
        .map_err(|e| format!("{program}: {e}"))?;
    if out.status.success() {
        Ok(String::from_utf8_lossy(&out.stdout).into_owned())
    } else {
        let err = String::from_utf8_lossy(&out.stderr);
        Err(format!("{program}: {}", err.trim()))
    }
}

/// `GET url` for `http://host:port/path` (a service's status page, the
/// connectivity page): the body of a 2xx answer, of at most 1 MiB.
pub async fn http_get(url: &str) -> Result<String, String> {
    use tokio::io::AsyncReadExt;
    let rest = url.strip_prefix("http://").ok_or(format!("{url}: only http:// URLs"))?;
    let (host, path) = rest.split_once('/').map_or((rest, "/".to_string()), |(h, p)| (h, format!("/{p}")));
    let io = async {
        let mut s = tokio::net::TcpStream::connect(host).await?;
        s.write_all(format!("GET {path} HTTP/1.0\r\nHost: {host}\r\nAccept: application/json\r\n\r\n").as_bytes())
            .await?;
        let mut raw = Vec::new();
        s.take(1 << 20).read_to_end(&mut raw).await?;
        Ok::<_, std::io::Error>(raw)
    };
    let raw = tokio::time::timeout(std::time::Duration::from_secs(5), io)
        .await
        .map_err(|_| format!("{url}: no answer in 5 s"))?
        .map_err(|e| format!("{url}: {e}"))?;
    let text = String::from_utf8_lossy(&raw);
    let (head, body) = text.split_once("\r\n\r\n").ok_or(format!("{url}: malformed answer"))?;
    match head.split_whitespace().nth(1) {
        Some(code) if code.starts_with('2') => Ok(body.to_string()),
        code => Err(format!("{url}: HTTP {}", code.unwrap_or("?"))),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[tokio::test]
    async fn output_errors_and_stdin() {
        assert_eq!(run("sh", &["-c", "echo hi"], None).await, Ok("hi\n".into()));
        assert_eq!(run("sh", &["-c", "echo no >&2; exit 3"], None).await, Err("sh: no".into()));
        assert_eq!(run("cat", &[], Some(b"fed")).await, Ok("fed".into()));
        assert!(run("/nonexistent/tool", &[], None).await.expect_err("missing").starts_with("/nonexistent/tool: "));
    }

    #[tokio::test]
    async fn http_get_needs_a_local_http_url() {
        assert!(http_get("https://example.org/").await.expect_err("https").contains("only http://"));
        assert!(http_get("http://127.0.0.1:1/x").await.is_err(), "nothing listens on port 1");
    }
}
