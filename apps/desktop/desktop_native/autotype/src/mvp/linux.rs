use std::{
    io::Write,
    process::{Command, Stdio},
};

use anyhow::{ensure, Result};

fn wayland() -> bool {
    std::env::var_os("WAYLAND_DISPLAY").is_some()
        || std::env::var("XDG_SESSION_TYPE").as_deref() == Ok("wayland")
}

fn run(program: &str, args: &[&str], input: &str) -> Result<String> {
    let mut child = Command::new(program)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    let write = child.stdin.take().unwrap().write_all(input.as_bytes());
    let result = child.wait_with_output()?;
    write?;
    ensure!(result.status.success(), "Autotype helper failed");
    Ok(String::from_utf8(result.stdout)?.trim_end().to_owned())
}

pub(super) fn target() -> Result<String> {
    let tool = if wayland() {
        ensure!(
            std::env::var("XDG_CURRENT_DESKTOP")
                .unwrap_or_default()
                .split(':')
                .any(|part| part == "KDE"),
            "Requires KDE Plasma on Wayland"
        );
        "/usr/bin/kdotool"
    } else {
        "/usr/bin/xdotool"
    };
    let id = run(tool, &["getactivewindow"], "")?;
    if wayland() {
        let uuid = id.trim_matches(['{', '}']);
        ensure!(
            uuid.len() == 36 && uuid.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-'),
            "Invalid KWin ID"
        );
    } else {
        ensure!(id.parse::<u64>()? > 0, "Invalid X11 window");
    }
    let title = run(tool, &["getwindowname", &id], "")?;
    ensure!(run(tool, &["getactivewindow"], "")? == id, "Focus changed");
    Ok(format!("{id}\n{title}"))
}

pub(super) fn send(text: &str) -> Result<()> {
    if wayland() {
        run("/usr/bin/ydotool", &["type", "--file", "-"], text)?;
    } else if text == "\t" {
        run("/usr/bin/xdotool", &["key", "--clearmodifiers", "Tab"], "")?;
    } else {
        run(
            "/usr/bin/xdotool",
            &["type", "--clearmodifiers", "--file", "-"],
            text,
        )?;
    }
    Ok(())
}

pub(super) fn supported(text: &str) -> bool {
    !wayland() || text.is_ascii()
}
