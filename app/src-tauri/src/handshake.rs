//! The engine's one line on stdout: `ready <port> <token>` (D50 (2)).
//! Anything else is refused, so a stray line can never become a port or a
//! token.

use crate::secret::Secret;

pub struct Handshake {
    pub port: u16,
    pub token: Secret,
}

const TOKEN_MIN: usize = 43; // secrets.token_urlsafe(32)
const TOKEN_MAX: usize = 128;

fn token_char(c: char) -> bool {
    c.is_ascii_alphanumeric() || c == '-' || c == '_'
}

pub fn parse(line: &str) -> Result<Handshake, String> {
    let line = line.strip_suffix('\n').unwrap_or(line);
    let line = line.strip_suffix('\r').unwrap_or(line);
    let parts: Vec<&str> = line.split(' ').collect();
    let refuse = || Err("the engine did not say `ready <port> <token>`".to_string());
    if parts.len() != 3 || parts[0] != "ready" {
        return refuse();
    }
    let (port, token) = (parts[1], parts[2]);
    if port.is_empty() || port.len() > 5 || !port.chars().all(|c| c.is_ascii_digit()) {
        return refuse();
    }
    let port: u32 = port.parse().map_err(|_| "bad port".to_string())?;
    if port == 0 || port > 65535 {
        return refuse();
    }
    if token.len() < TOKEN_MIN || token.len() > TOKEN_MAX || !token.chars().all(token_char) {
        return refuse();
    }
    Ok(Handshake { port: port as u16, token: Secret::new(token.to_string()) })
}

#[cfg(test)]
mod tests {
    use super::*;

    const TOKEN: &str = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNO_-";

    #[test]
    fn the_engines_line_is_read() {
        let h = parse(&format!("ready 51234 {TOKEN}\n")).unwrap();
        assert_eq!(h.port, 51234);
        assert_eq!(h.token.expose(), TOKEN);
        let h = parse(&format!("ready 1 {TOKEN}\r\n")).unwrap();
        assert_eq!(h.port, 1);
    }

    #[test]
    fn anything_else_is_refused() {
        let bad = [
            String::new(),
            "ready".into(),
            format!("ready  51234 {TOKEN}"),
            format!("ready 51234 {TOKEN} extra"),
            format!("Ready 51234 {TOKEN}"),
            format!(" ready 51234 {TOKEN}"),
            format!("ready 0 {TOKEN}"),
            format!("ready 65536 {TOKEN}"),
            format!("ready +5123 {TOKEN}"),
            format!("ready 5123x {TOKEN}"),
            format!("ready 123456 {TOKEN}"),
            "ready 51234 short".into(),
            format!("ready 51234 {}", "a".repeat(129)),
            format!("ready 51234 {}=", &TOKEN[..43]),
            format!("ready 51234 {}/", &TOKEN[..43]),
            format!("ready 51234\t{TOKEN}"),
            format!("ready 51234 {TOKEN}\n\n"),
        ];
        for line in bad {
            assert!(parse(&line).is_err(), "accepted {line:?}");
        }
    }

    #[test]
    fn a_refusal_never_repeats_the_line() {
        let err = parse(&format!("ready 0 {TOKEN}")).err().unwrap();
        assert!(!err.contains(TOKEN));
    }
}
