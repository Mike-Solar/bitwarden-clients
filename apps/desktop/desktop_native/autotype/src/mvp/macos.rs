use anyhow::{ensure, Result};
use std::{
    io::Write,
    process::{Command, Stdio},
};

fn run(script: &str, input: &str) -> Result<String> {
    let mut child = Command::new("/usr/bin/osascript")
        .args(["-e", script])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()?;
    let write = child.stdin.take().unwrap().write_all(input.as_bytes());
    let result = child.wait_with_output()?;
    write?;
    ensure!(result.status.success(), "System Events failed");
    Ok(String::from_utf8(result.stdout)?.trim_end().to_owned())
}

pub(super) fn target() -> Result<String> {
    run(
        r#"tell application "System Events"
        tell first application process whose frontmost is true
            return (unix id as text) & linefeed & (name of front window as text)
        end tell
    end tell"#,
        "",
    )
}

pub(super) fn send(text: &str) -> Result<()> {
    if text == "\t" {
        run(r#"tell application "System Events" to key code 48"#, "")?;
    } else {
        run(
            r#"set payload to read (POSIX file "/dev/stdin") as «class utf8»
        tell application "System Events" to keystroke payload"#,
            text,
        )?;
    }
    Ok(())
}
