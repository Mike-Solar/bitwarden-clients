use std::{
    sync::Mutex,
    time::{Duration, Instant},
};

use anyhow::{ensure, Context, Result};

use super::windowing::{send, target};

static PENDING: Mutex<Option<(Instant, String)>> = Mutex::new(None);

pub(super) fn capture() -> Result<String> {
    let mut pending = PENDING.lock().map_err(|_| anyhow::anyhow!("Unavailable"))?;
    *pending = None;
    let current = target()?;
    let (id, title) = current.split_once('\n').context("Missing title")?;
    ensure!(!id.is_empty() && !title.trim().is_empty(), "Invalid target");
    let title = title.to_owned();
    *pending = Some((Instant::now(), current));
    Ok(title)
}

fn fields(input: &str) -> Result<(&str, &str)> {
    let (user, password) = input.split_once('\t').context("Missing separator")?;
    ensure!(
        !user.is_empty()
            && !password.is_empty()
            && !user.chars().chain(password.chars()).any(char::is_control),
        "Invalid fields"
    );
    Ok((user, password))
}

pub(super) fn fill(input: &[u16]) -> Result<()> {
    let (start, expected) = PENDING
        .lock()
        .map_err(|_| anyhow::anyhow!("Unavailable"))?
        .take()
        .context("No target")?;
    let text = String::from_utf16(input)?;
    let (user, password) = fields(&text)?;
    #[cfg(target_os = "linux")]
    ensure!(
        super::windowing::supported(&text),
        "Unsupported keyboard input"
    );
    for field in [user, "\t", password] {
        ensure!(
            target()? == expected && start.elapsed() < Duration::from_secs(5),
            "Target changed or expired"
        );
        send(field)?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn validates_fields() {
        assert_eq!(fields("用户\tp@ss").unwrap(), ("用户", "p@ss"));
        for invalid in ["", "\tp", "a\t", "a\tb\tc", "a\tb\n", "a\t\0"] {
            assert!(fields(invalid).is_err());
        }
    }
}
