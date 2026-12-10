//! The host's client for the engine (D61). The address is always
//! `http://127.0.0.1:<port>` from the handshake; the path is always one from
//! `endpoints::Call`; the token goes only in the `Authorization` header.
//! Proxies are never used, so a request cannot leave the machine.

use std::io::{BufRead, BufReader};
use std::time::Duration;

use serde::Serialize;
use serde_json::Value;

use crate::endpoints::{Call, Method};
use crate::secret::Secret;

const LOOPBACK: &str = "127.0.0.1";
const BODY_LIMIT: u64 = 64 * 1024 * 1024;

#[derive(Debug, Clone, Serialize, PartialEq)]
pub struct ApiError {
    pub status: u16,
    pub message: String,
}

impl ApiError {
    pub fn local(message: impl Into<String>) -> Self {
        ApiError { status: 0, message: message.into() }
    }
}

pub struct Engine {
    port: u16,
    token: Secret,
    agent: ureq::Agent,
    stream_agent: ureq::Agent,
}

fn agent(timeout: Option<Duration>) -> ureq::Agent {
    ureq::Agent::config_builder()
        .proxy(None)
        .http_status_as_error(false)
        .max_redirects(0)
        .timeout_global(timeout)
        .timeout_connect(Some(Duration::from_secs(5)))
        .build()
        .into()
}

/// One server-sent event, as the engine writes it (engine/api/app.py `_sse`).
#[derive(Debug, Clone, PartialEq)]
pub struct SseEvent {
    pub id: Option<String>,
    pub kind: String,
    pub data: String,
}

/// Lines in, events out. Comments (`: keepalive`) and unknown fields are
/// ignored; an event is dispatched at its blank line.
#[derive(Default)]
pub struct SseParser {
    id: Option<String>,
    kind: Option<String>,
    data: Vec<String>,
}

impl SseParser {
    pub fn push(&mut self, line: &str) -> Option<SseEvent> {
        let line = line.strip_suffix('\n').unwrap_or(line);
        let line = line.strip_suffix('\r').unwrap_or(line);
        if line.is_empty() {
            if self.data.is_empty() {
                self.id = None;
                self.kind = None;
                return None;
            }
            let event = SseEvent {
                id: self.id.take(),
                kind: self.kind.take().unwrap_or_else(|| "message".into()),
                data: std::mem::take(&mut self.data).join("\n"),
            };
            return Some(event);
        }
        if line.starts_with(':') {
            return None;
        }
        let (field, value) = match line.split_once(':') {
            Some((f, v)) => (f, v.strip_prefix(' ').unwrap_or(v)),
            None => (line, ""),
        };
        match field {
            "id" => self.id = Some(value.to_string()),
            "event" => self.kind = Some(value.to_string()),
            "data" => self.data.push(value.to_string()),
            _ => {}
        }
        None
    }
}

impl Engine {
    pub fn new(port: u16, token: Secret) -> Self {
        Engine { port, token, agent: agent(Some(Duration::from_secs(60))), stream_agent: agent(None) }
    }

    /// A second client to the same engine, for a stream that may last as
    /// long as a run.
    pub fn clone_for_stream(&self) -> Engine {
        Engine::new(self.port, Secret::new(self.token.expose().to_string()))
    }

    pub fn url(&self, path: &str) -> String {
        format!("http://{LOOPBACK}:{}{}", self.port, path)
    }

    fn auth(&self) -> String {
        format!("Bearer {}", self.token.expose())
    }

    /// One request, one JSON answer. A refusal from the engine comes back as
    /// its status and its own `error` text.
    pub fn call(&self, call: &Call) -> Result<Value, ApiError> {
        let (method, path, body) = call.request().map_err(ApiError::local)?;
        let url = self.url(&path);
        let auth = self.auth();
        let sent = match (method, body) {
            (Method::Get, _) => self.agent.get(&url).header("Authorization", &auth).call(),
            (Method::Post, body) => self.agent.post(&url).header("Authorization", &auth)
                .send_json(body.unwrap_or_else(|| serde_json::json!({}))),
            (Method::Put, body) => self.agent.put(&url).header("Authorization", &auth)
                .send_json(body.unwrap_or_else(|| serde_json::json!({}))),
            (Method::Delete, _) => self.agent.delete(&url).header("Authorization", &auth).call(),
        };
        let mut response = sent.map_err(|e| ApiError::local(format!("the engine did not answer: {e}")))?;
        let status = response.status().as_u16();
        let text = response.body_mut().with_config().limit(BODY_LIMIT).read_to_string()
            .map_err(|e| ApiError::local(format!("the engine's answer could not be read: {e}")))?;
        let value: Value = serde_json::from_str(&text)
            .map_err(|_| ApiError { status, message: "the engine's answer was not JSON".into() })?;
        if (200..300).contains(&status) {
            Ok(value)
        } else {
            let message = value.get("error").and_then(Value::as_str).unwrap_or("refused").to_string();
            Err(ApiError { status, message })
        }
    }

    /// Follow GET /events until the engine ends the stream, or `keep_going`
    /// says to stop. Each event is handed to `on_event`.
    pub fn follow(
        &self,
        mut on_event: impl FnMut(SseEvent),
        keep_going: impl Fn() -> bool,
    ) -> Result<(), ApiError> {
        let (_, path, _) = Call::Events.request().map_err(ApiError::local)?;
        let mut response = self.stream_agent.get(&self.url(&path))
            .header("Authorization", &self.auth())
            .header("Accept", "text/event-stream")
            .call()
            .map_err(|e| ApiError::local(format!("the engine did not answer: {e}")))?;
        let status = response.status().as_u16();
        if status != 200 {
            let text = response.body_mut().read_to_string().unwrap_or_default();
            let message = serde_json::from_str::<Value>(&text).ok()
                .and_then(|v| v.get("error").and_then(Value::as_str).map(str::to_string))
                .unwrap_or_else(|| "refused".into());
            return Err(ApiError { status, message });
        }
        let reader = BufReader::new(response.body_mut().as_reader());
        let mut parser = SseParser::default();
        for line in reader.lines() {
            if !keep_going() {
                break;
            }
            let line = match line {
                Ok(line) => line,
                Err(_) => break,
            };
            if let Some(event) = parser.push(&line) {
                on_event(event);
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn engine() -> Engine {
        Engine::new(54321, Secret::new("t".repeat(43)))
    }

    #[test]
    fn every_url_is_loopback() {
        let e = engine();
        assert_eq!(e.url("/history"), "http://127.0.0.1:54321/history");
        for call in [Call::History, Call::Start, Call::Events, Call::SettingsGet] {
            let (_, path, _) = call.request().unwrap();
            assert!(e.url(&path).starts_with("http://127.0.0.1:54321/"));
        }
    }

    #[test]
    fn a_closed_port_is_an_error_without_the_token() {
        // Port 1 on loopback: nothing listens there.
        let e = Engine::new(1, Secret::new("secret-token-value-that-must-not-leak-0000000".into()));
        let err = e.call(&Call::History).unwrap_err();
        assert_eq!(err.status, 0);
        assert!(!err.message.contains("secret-token"), "{}", err.message);
    }

    #[test]
    fn a_bad_value_is_refused_before_anything_is_sent() {
        let e = Engine::new(1, Secret::new("t".repeat(43)));
        let err = e.call(&Call::RunLines { run_id: "../settings".into() }).unwrap_err();
        assert_eq!(err.status, 0);
        assert!(err.message.contains("not an id"));
    }

    #[test]
    fn server_sent_events_are_parsed_as_the_engine_writes_them() {
        let mut p = SseParser::default();
        let lines = [
            "id: run-1:3", "event: journal", "data: {\"entry_no\": 3}", "",
            ": keepalive", "",
            "event: status", "data: {\"state\": \"working\"}", "",
        ];
        let events: Vec<SseEvent> = lines.iter().filter_map(|l| p.push(l)).collect();
        assert_eq!(events, vec![
            SseEvent { id: Some("run-1:3".into()), kind: "journal".into(),
                       data: "{\"entry_no\": 3}".into() },
            SseEvent { id: None, kind: "status".into(), data: "{\"state\": \"working\"}".into() },
        ]);
    }
}
