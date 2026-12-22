//! Connects: a terminal (local, or `ssh core hostctl ...` from the laptop) →
//! hostd's unix-socket API.

use serde_json::{Value, json};
use std::io::{Read, Write};
use std::os::unix::net::UnixStream;
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const USAGE: &str = "usage: hostctl apps | ps | problems | open ID | close ID | restart ID | switch ID | action TYPE [KEY=VALUE...] | get PATH";

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let a: Vec<&str> = args.iter().map(String::as_str).collect();
    match run(&a, &socket()) {
        Ok(out) => {
            println!("{out}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("hostctl: {e}");
            ExitCode::FAILURE
        }
    }
}

/// One command: what to print, or the error.
fn run(a: &[&str], sock: &Path) -> Result<String, String> {
    let call = |method: &str, path: &str, body: Option<&Value>| call(sock, method, path, body);
    match a {
        ["apps"] => call("GET", "/v1/apps", None).map(|v| table(&v, row_app)),
        ["ps"] => call("GET", "/v1/instances", None).map(|v| table(&v, row_instance)),
        ["problems"] => call("GET", "/v1/apps/problems", None).map(|v| pretty(&v)),
        ["open", id] => call("POST", &format!("/v1/apps/{id}/open"), None).map(|v| pretty(&v)),
        [verb @ ("close" | "restart" | "switch"), id] => {
            call("POST", &format!("/v1/instances/{id}/{verb}"), None).map(|v| pretty(&v))
        }
        ["action", kind, kv @ ..] => {
            let args: serde_json::Map<String, Value> = kv
                .iter()
                .filter_map(|p| p.split_once('='))
                .map(|(k, v)| (k.to_string(), serde_json::from_str(v).unwrap_or_else(|_| Value::String(v.into()))))
                .collect();
            call("POST", "/v1/actions", Some(&json!({"type": kind, "args": args}))).map(|v| pretty(&v))
        }
        ["get", path] => call("GET", path, None).map(|v| pretty(&v)),
        _ => Err(USAGE.to_string()),
    }
}

fn socket() -> PathBuf {
    if let Some(s) = std::env::var_os("HOSTD_SOCKET") {
        return s.into();
    }
    let runtime = std::env::var_os("XDG_RUNTIME_DIR")
        .map_or_else(|| PathBuf::from(format!("/run/user/{}", uid())), PathBuf::from);
    runtime.join("hostd.sock")
}

fn uid() -> u32 {
    use std::os::unix::fs::MetadataExt;
    std::fs::metadata("/proc/self").map_or(0, |m| m.uid())
}

/// One HTTP/1.1 request over the socket; the JSON answer or hostd's error message.
fn call(sock: &Path, method: &str, path: &str, body: Option<&Value>) -> Result<Value, String> {
    let mut s = UnixStream::connect(sock).map_err(|e| format!("cannot reach hostd at {}: {e}", sock.display()))?;
    let body = body.map_or_default(Value::to_string);
    write!(
        s,
        "{method} {path} HTTP/1.1\r\nHost: hostd\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}",
        body.len()
    )
    .map_err(|e| e.to_string())?;
    let mut raw = Vec::new();
    s.read_to_end(&mut raw).map_err(|e| e.to_string())?;
    parse_response(&raw)
}

fn parse_response(raw: &[u8]) -> Result<Value, String> {
    let text = String::from_utf8_lossy(raw);
    let (head, rest) = text.split_once("\r\n\r\n").ok_or("malformed answer")?;
    let status: u16 = head.split_whitespace().nth(1).and_then(|s| s.parse().ok()).ok_or("malformed status line")?;
    let chunked = head.to_ascii_lowercase().contains("transfer-encoding: chunked");
    let body = if chunked { dechunk(rest) } else { rest.to_string() };
    let v: Value = serde_json::from_str(&body).unwrap_or(Value::Null);
    if status >= 400 {
        return Err(v
            .pointer("/error/message")
            .and_then(Value::as_str)
            .map_or_else(|| format!("HTTP {status}"), String::from));
    }
    Ok(v)
}

fn dechunk(mut s: &str) -> String {
    let mut out = String::new();
    while let Some((size, rest)) = s.split_once("\r\n") {
        let n = usize::from_str_radix(size.trim(), 16).unwrap_or(0);
        if n == 0 || rest.len() < n {
            break;
        }
        out.push_str(&rest[..n]);
        s = rest[n..].trim_start_matches("\r\n");
    }
    out
}

fn pretty(v: &Value) -> String {
    serde_json::to_string_pretty(v).unwrap_or_default()
}

fn table(v: &Value, row: impl Fn(&Value) -> String) -> String {
    v.as_array().map_or_default(|a| a.iter().map(row).collect::<Vec<_>>().join("\n"))
}

fn row_app(x: &Value) -> String {
    let s = &x["spec"];
    let txt = |k: &str| s[k].as_str().unwrap_or("").to_string();
    format!("{:<40} {:<10} {:<6} {}", txt("id"), txt("surface"), txt("gpu"), txt("name"))
}

fn row_instance(x: &Value) -> String {
    let txt = |k: &str| x[k].as_str().unwrap_or("").to_string();
    format!("{:<40} {:<9} {}", txt("id"), txt("state"), txt("unit"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::BufRead;
    use std::os::unix::net::UnixListener;

    /// A socket answering each request with `answer`; the request lines it got.
    fn serve(answer: &'static str) -> (tempfile::TempDir, PathBuf, std::sync::mpsc::Receiver<String>) {
        let dir = tempfile::tempdir().expect("tmp");
        let path = dir.path().join("s");
        let listener = UnixListener::bind(&path).expect("bind");
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            for stream in listener.incoming().flatten() {
                let mut r = std::io::BufReader::new(stream);
                let mut line = String::new();
                let _ = r.read_line(&mut line);
                let _ = tx.send(line.trim().to_string());
                // Read the whole request (headers, then the body) before answering:
                // closing with unread bytes resets the connection.
                let (mut head, mut length) = (String::new(), 0);
                while r.read_line(&mut head).is_ok_and(|n| n > 2) {
                    if let Some(v) = head.to_ascii_lowercase().strip_prefix("content-length:") {
                        length = v.trim().parse().unwrap_or(0);
                    }
                    head.clear();
                }
                let _ = r.read_exact(&mut vec![0; length]);
                let _ = r.get_mut().write_all(answer.as_bytes());
            }
        });
        (dir, path, rx)
    }

    #[test]
    fn commands_become_requests() {
        let (_d, sock, rx) = serve("HTTP/1.1 200 OK\r\n\r\n{\"status\":\"applied\"}");
        for (args, line) in [
            (vec!["open", "steam"], "POST /v1/apps/steam/open HTTP/1.1"),
            (vec!["close", "steam"], "POST /v1/instances/steam/close HTTP/1.1"),
            (vec!["switch", "steam"], "POST /v1/instances/steam/switch HTTP/1.1"),
            (vec!["restart", "lab"], "POST /v1/instances/lab/restart HTTP/1.1"),
            (vec!["problems"], "GET /v1/apps/problems HTTP/1.1"),
            (vec!["action", "audio.volume.set", "percent=+5"], "POST /v1/actions HTTP/1.1"),
            (vec!["get", "/v1/version"], "GET /v1/version HTTP/1.1"),
        ] {
            assert!(run(&args, &sock).expect("ok").contains("applied"));
            assert_eq!(rx.recv().expect("request"), line);
        }
        assert_eq!(run(&["dance"], &sock), Err(USAGE.to_string()));
    }

    #[test]
    fn lists_as_tables() {
        let (_d, sock, _rx) = serve(
            "HTTP/1.1 200 OK\r\n\r\n[{\"spec\":{\"id\":\"steam\",\"surface\":\"window\",\"gpu\":\"none\",\"name\":\"Steam\"}}]",
        );
        let out = run(&["apps"], &sock).expect("ok");
        assert!(out.starts_with("steam ") && out.ends_with(" Steam"), "{out}");
        let (_d, sock, _rx) =
            serve("HTTP/1.1 200 OK\r\n\r\n[{\"id\":\"lab\",\"state\":\"running\",\"unit\":\"lab.service\"}]");
        assert!(run(&["ps"], &sock).expect("ok").contains("running"));
    }

    #[test]
    fn no_hostd_is_a_clear_error() {
        let err = run(&["ps"], Path::new("/nonexistent/hostd.sock")).expect_err("no socket");
        assert!(err.starts_with("cannot reach hostd at /nonexistent/hostd.sock"), "{err}");
    }

    #[test]
    fn plain_and_chunked_answers() {
        let plain = b"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\n\r\n{\"a\":1}";
        assert_eq!(parse_response(plain), Ok(json!({"a": 1})));
        let chunked = b"HTTP/1.1 200 OK\r\ntransfer-encoding: chunked\r\n\r\n4\r\n{\"a\"\r\n3\r\n:1}\r\n0\r\n\r\n";
        assert_eq!(parse_response(chunked), Ok(json!({"a": 1})));
        let error =
            b"HTTP/1.1 409 Conflict\r\n\r\n{\"error\":{\"code\":\"gpu_busy\",\"message\":\"GPU busy: python3\"}}";
        assert_eq!(parse_response(error), Err("GPU busy: python3".into()));
    }
}
