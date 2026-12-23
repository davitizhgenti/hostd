//! Connects: the host model → HTTP on a unix socket (the shell, hostctl, and
//! Caddy for the phone), plus a WebSocket event stream.
//!
//! The socket's file mode is the access control: only its owner can connect.
//! Caddy adds TLS and a password in front of it for other devices.

use crate::host::{Error, Host};
use crate::units::Units;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde_json::{Value, json};
use std::sync::Arc;

/// The API's routes over `host`.
pub fn router<U: Units>(host: Arc<Host<U>>) -> Router {
    Router::new()
        .route("/v1/version", get(version))
        .route("/v1/apps", get(apps::<U>))
        .route("/v1/apps/problems", get(problems::<U>))
        .route("/v1/apps/{id}/open", post(open::<U>))
        .route("/v1/catalog/{id}/status", get(status::<U>))
        .route("/v1/instances", get(instances::<U>))
        .route("/v1/instances/{id}/{verb}", post(instance::<U>))
        .route("/v1/windows/back", post(back))
        .route("/v1/audio", get(|| async { Json(crate::sys::audio().await) }))
        .route("/v1/display", get(|| async { Json(crate::sys::display().await) }))
        .route("/v1/network", get(network::<U>))
        .route("/v1/actions", get(|| async { Json(json!([])) }).post(action::<U>))
        .route("/v1/events", get(events::<U>))
        .fallback(|| async { err(StatusCode::NOT_FOUND, "not_found", "no such endpoint") })
        .with_state(host)
}

fn err(status: StatusCode, code: &str, message: &str) -> Response {
    (status, Json(json!({"error": {"code": code, "message": message}}))).into_response()
}

fn done(r: Result<(), Error>) -> Response {
    match r {
        Ok(()) => Json(json!({"status": "applied"})).into_response(),
        Err(e) => {
            let status = match e {
                Error::NotFound(_) => StatusCode::NOT_FOUND,
                Error::GpuBusy(_) => StatusCode::CONFLICT,
                Error::Failed(_) => StatusCode::BAD_GATEWAY,
            };
            err(status, e.code(), &e.to_string())
        }
    }
}

async fn version() -> Json<Value> {
    Json(json!({"version": env!("CARGO_PKG_VERSION")}))
}

async fn apps<U: Units>(State(h): State<Arc<Host<U>>>) -> Json<Value> {
    Json(h.apps_json().await)
}

async fn problems<U: Units>(State(h): State<Arc<Host<U>>>) -> Json<Value> {
    Json(h.problems().await)
}

async fn instances<U: Units>(State(h): State<Arc<Host<U>>>) -> Json<Value> {
    Json(h.instances_json().await)
}

async fn network<U: Units>(State(h): State<Arc<Host<U>>>) -> Json<crate::net::Network> {
    Json(h.network().await)
}

async fn status<U: Units>(State(h): State<Arc<Host<U>>>, Path(id): Path<String>) -> Response {
    match h.status(&id).await {
        Ok(v) => Json(v).into_response(),
        Err(e) => done(Err(e)),
    }
}

async fn open<U: Units>(State(h): State<Arc<Host<U>>>, Path(id): Path<String>) -> Response {
    done(h.open(&id).await)
}

async fn instance<U: Units>(State(h): State<Arc<Host<U>>>, Path((id, verb)): Path<(String, String)>) -> Response {
    match verb.as_str() {
        "close" => done(h.close(&id).await),
        "restart" => done(h.restart(&id).await),
        "switch" => done(h.switch(&id).await),
        _ => err(StatusCode::NOT_FOUND, "not_found", "verbs: close, restart, switch"),
    }
}

async fn back() -> Response {
    done(crate::sys::back().await.map_err(Error::Failed))
}

async fn action<U: Units>(State(h): State<Arc<Host<U>>>, Json(body): Json<Value>) -> Response {
    let kind = body.get("type").and_then(Value::as_str).unwrap_or_default();
    let args = body.get("args").cloned().unwrap_or(Value::Null);
    match crate::sys::action(kind, &args).await {
        Ok(event) => {
            h.emit(event);
            Json(json!({"status": "applied"})).into_response()
        }
        Err(e) => err(StatusCode::BAD_REQUEST, "failed", &e),
    }
}

async fn events<U: Units>(State(h): State<Arc<Host<U>>>, ws: WebSocketUpgrade) -> Response {
    ws.on_upgrade(move |socket| stream(socket, h))
}

async fn stream<U: Units>(mut socket: WebSocket, h: Arc<Host<U>>) {
    let mut rx = h.subscribe();
    loop {
        tokio::select! {
            ev = rx.recv() => {
                let kind = match ev {
                    Ok(k) => k,
                    Err(tokio::sync::broadcast::error::RecvError::Lagged(_)) => "hostd.resync".into(),
                    Err(_) => return,
                };
                if socket.send(Message::Text(json!({"type": kind}).to_string().into())).await.is_err() {
                    return;
                }
            }
            msg = socket.recv() => match msg {
                Some(Ok(Message::Close(_)) | Err(_)) | None => return,
                Some(Ok(_)) => {}
            },
        }
    }
}
