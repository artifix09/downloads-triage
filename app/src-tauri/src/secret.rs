//! The engine's per-launch token (D50, D61). It lives in the host's memory
//! only: it has no `Display`, its `Debug` hides it, it is never serialised,
//! and only the client reads it, to build the `Authorization` header.

pub struct Secret(String);

impl Secret {
    pub(crate) fn new(value: String) -> Self {
        Secret(value)
    }

    pub(crate) fn expose(&self) -> &str {
        &self.0
    }
}

impl std::fmt::Debug for Secret {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("Secret(***)")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn debug_never_shows_the_value() {
        let secret = Secret::new("abc123-the-token".into());
        let shown = format!("{secret:?} {:?}", Some(&secret));
        assert!(!shown.contains("abc123"), "{shown}");
        assert_eq!(secret.expose(), "abc123-the-token");
    }
}
