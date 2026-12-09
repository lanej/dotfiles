//! The Kitty picker uses the original client's terminal connection, including across SSH.
use crate::util::{flag, native, nonce, number, origin_id, pane_id, session, snapshot, text};
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use serde_json::Value;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::os::fd::{AsFd, AsRawFd};
use std::path::Path;
use unicode_width::UnicodeWidthChar;

struct RawInput(libc::termios);

impl RawInput {
    fn enter() -> Result<Self> {
        let mut original = std::mem::MaybeUninit::uninit();
        // stdin is the pseudo-terminal allocated for this command pane.
        if unsafe { libc::tcgetattr(0, original.as_mut_ptr()) } != 0 {
            return Err(io::Error::last_os_error().into());
        }
        let original = unsafe { original.assume_init() };
        let mut raw = original;
        unsafe { libc::cfmakeraw(&mut raw) };
        // A helper left behind by a disconnected Kitty client must release its pane.
        raw.c_cc[libc::VMIN] = 0;
        raw.c_cc[libc::VTIME] = 80;
        if unsafe { libc::tcsetattr(0, libc::TCSANOW, &raw) } != 0 {
            return Err(io::Error::last_os_error().into());
        }
        Ok(Self(original))
    }
}

impl Drop for RawInput {
    fn drop(&mut self) {
        unsafe { libc::tcsetattr(0, libc::TCSANOW, &self.0) };
    }
}

fn terminal(panes: &[Value], id: u64) -> Result<&Value> {
    panes
        .iter()
        .find(|p| p["id"].as_u64() == Some(id) && !flag(p, "is_plugin") && !flag(p, "exited"))
        .context("The terminal pane is unavailable")
}

pub fn run() -> Result<()> {
    let session = session()?;
    let server = crate::context::Session::resolve(&session)?;
    let origin = origin_id()?;
    let panes = snapshot(&session, "panes")?;
    let pane = terminal(&panes, origin)?;
    // zssh started inside Zellij creates a tab running this SSH command. Forward
    // the shortcut through its PTY so the remote session resolves its own files.
    if pane["terminal_command"]
        .as_str()
        .is_some_and(|cmd| cmd.starts_with("ssh -t ") && cmd.contains(crate::session::ZSSH_ATTACH))
    {
        native(
            &session,
            &[
                "action",
                "write-chars",
                "--pane-id",
                &origin.to_string(),
                "\x1b[24;7~",
            ],
        )?;
        return Ok(());
    }
    let receiver = terminal(&panes, pane_id()?)?;
    let cwd = Path::new(text(pane, "pane_cwd")?);
    ensure!(
        cwd.is_absolute(),
        "The source pane has no absolute working directory"
    );
    let ticket = nonce()?;
    let marker = format!(
        "dotfiles-hints-v2://{ticket}/{}/{}/{}/{}/{}/{}",
        number(pane, "pane_content_x")?,
        number(pane, "pane_content_y")?,
        number(pane, "pane_content_columns")?,
        number(pane, "pane_content_rows")?,
        number(receiver, "pane_content_x")?,
        number(receiver, "pane_content_y")?
    );
    let raw = RawInput::enter()?;
    // The cursor stays over this link. Kitty checks it before writing to the receiver.
    print!("\x1b[H\x1b]8;;{marker}\x1b\\Choose a link or file\x1b]8;;\x1b\\\r");
    io::stdout().flush()?;
    // Consume exactly one byte before poll, even if the reply is already in the tty.
    let mut tty = std::fs::File::from(io::stdin().as_fd().try_clone_to_owned()?);
    let mut ack = [0; 1];
    if tty.read(&mut ack)? != 1 || ack != *b"!" {
        return Ok(());
    }
    // A detached client may leave the receiver open. Give the human picker five minutes,
    // then let this disposable pane close even when the original SSH connection survives.
    let mut descriptor = libc::pollfd {
        fd: tty.as_raw_fd(),
        events: libc::POLLIN,
        revents: 0,
    };
    if unsafe { libc::poll(&mut descriptor, 1, 300_000) } <= 0 {
        return Ok(());
    }
    let mut reply = Vec::new();
    let mut input = BufReader::new(tty);
    let mut limited = input.by_ref().take(16 * 1024);
    // The terminating period is outside the URL-safe base64 alphabet. No newline is sent.
    loop {
        let bytes = limited.fill_buf()?;
        if bytes.is_empty() || bytes.iter().any(|byte| matches!(byte, 3 | 27)) {
            return Ok(());
        }
        if let Some(end) = bytes.iter().position(|byte| *byte == b'.') {
            reply.extend_from_slice(&bytes[..end]);
            break;
        }
        reply.extend_from_slice(bytes);
        let count = bytes.len();
        limited.consume(count);
    }
    drop(raw);
    let reply = std::str::from_utf8(&reply)?
        .strip_prefix(&ticket)
        .context("This hint belongs to a different picker")?;
    if reply.is_empty() {
        return Ok(());
    }
    if let Err(error) = server
        .validate(&session)
        .and_then(|()| open(&session, origin, pane, cwd, reply))
    {
        // A failed tiled split may have hidden this receiver. Bring its message back.
        let _ = native(
            &session,
            &["action", "focus-pane-id", &pane_id()?.to_string()],
        );
        eprintln!("\x1b[2J\x1b[HOpen file: {error:#}\nPress Enter to close.");
        let _ = input.read_line(&mut String::new());
    }
    Ok(())
}

fn open(session: &str, origin: u64, pane: &Value, cwd: &Path, reply: &str) -> Result<()> {
    let target: crate::file_routes::Target =
        serde_json::from_slice(&URL_SAFE_NO_PAD.decode(reply)?)?;
    let panes = snapshot(session, "panes")?;
    let current = terminal(&panes, origin)?;
    ensure!(
        current["tab_id"] == pane["tab_id"] && current["pane_cwd"] == pane["pane_cwd"],
        "The source pane moved or changed directories"
    );
    crate::file_routes::open(session, origin, pane, cwd, target)
}

/// A bounded preview rectangle. The outer two rows are reserved for the
/// filename and keyboard help; icat owns scaling in *pixel* coordinates.
fn image_rectangle(columns: u16, rows: u16) -> Option<String> {
    if columns == 0 || rows < 3 {
        return None;
    }
    Some(format!("{columns}x{}@0x1", rows - 2))
}

fn terminal_dimensions() -> Result<(u16, u16)> {
    let mut size: libc::winsize = unsafe { std::mem::zeroed() };
    if unsafe { libc::ioctl(0, libc::TIOCGWINSZ, &mut size) } < 0 {
        return Err(io::Error::last_os_error().into());
    }
    Ok((size.ws_col, size.ws_row))
}

struct PreviewTerminal(libc::termios);

impl PreviewTerminal {
    fn enter() -> Result<Self> {
        let mut original = std::mem::MaybeUninit::uninit();
        if unsafe { libc::tcgetattr(0, original.as_mut_ptr()) } != 0 {
            return Err(io::Error::last_os_error().into());
        }
        let original = unsafe { original.assume_init() };
        let mut raw = original;
        unsafe { libc::cfmakeraw(&mut raw) };
        // A short read timeout lets a resize be observed even when Zellij does
        // not forward SIGWINCH to the child process.
        raw.c_cc[libc::VMIN] = 0;
        raw.c_cc[libc::VTIME] = 1;
        if unsafe { libc::tcsetattr(0, libc::TCSANOW, &raw) } != 0 {
            return Err(io::Error::last_os_error().into());
        }
        print!("\x1b[?1049h\x1b[?25l");
        io::stdout().flush()?;
        Ok(Self(original))
    }
}

impl Drop for PreviewTerminal {
    fn drop(&mut self) {
        print!("\x1b[?25h\x1b[?1049l");
        let _ = io::stdout().flush();
        unsafe { libc::tcsetattr(0, libc::TCSANOW, &self.0) };
    }
}

/// Trim to terminal *cells*, not Unicode codepoints. Image paths can contain
/// terminal control characters and must never be printed unsanitized.
fn chrome_label(value: &str, columns: usize) -> String {
    let mut result = String::new();
    let mut used = 0;
    for character in value.chars().filter(|c| !c.is_control()) {
        let width = character.width().unwrap_or(0);
        if used + width > columns {
            break;
        }
        used += width;
        result.push(character);
    }
    result
}

fn render_image(path: &str, columns: u16, rows: u16) -> Result<()> {
    print!("\x1b[2J\x1b[H");
    if let Some(place) = image_rectangle(columns, rows) {
        let filename = Path::new(path)
            .file_name()
            .and_then(|name| name.to_str())
            .unwrap_or(path);
        // Truncate the chrome so wrapping never shifts the image rectangle.
        let heading = chrome_label(filename, columns as usize);
        print!("\x1b[1;1H{heading}");
        let footer = "q/Esc/Enter close  |  Fit: 100% maximum";
        let footer = chrome_label(footer, columns as usize);
        print!("\x1b[{rows};1H{footer}");
        io::stdout().flush()?;
        // --place limits the image to the pane. --scale-up=no is essential:
        // a tiny image remains tiny even inside a fullscreen pane.
        // icat owns actual pixel dimensions (not terminal-cell approximations).
        let status = std::process::Command::new("kitten")
            .args([
                "icat",
                "--place",
                &place,
                "--scale-up=no",
                "--align=center",
                "--transfer-mode=stream",
                "--stdin=no",
                "--",
                path,
            ])
            .status()?;
        ensure!(status.success(), "icat exited with {status}");
    }
    io::stdout().flush()?;
    Ok(())
}

pub fn view(path: &str) -> Result<()> {
    ensure!(
        unsafe { libc::isatty(0) } == 1,
        "Image preview requires a terminal"
    );
    let _terminal = PreviewTerminal::enter()?;
    let mut last_dimensions = None;
    let mut stdin = io::stdin();
    let mut buffer = [0u8; 32];
    loop {
        let dimensions = terminal_dimensions()?;
        if last_dimensions != Some(dimensions) {
            render_image(path, dimensions.0, dimensions.1)?;
            last_dimensions = Some(dimensions);
        }
        match stdin.read(&mut buffer) {
            Ok(0) => {} // VTIME expiration, not EOF on a raw tty.
            Ok(count)
                if buffer[..count]
                    .iter()
                    .any(|key| matches!(*key, b'q' | 27 | b'\r' | b'\n' | 3)) =>
            {
                break
            }
            Ok(_) => {}
            Err(err) if err.kind() == io::ErrorKind::Interrupted => {}
            Err(err) => return Err(err.into()),
        }
    }
    Ok(())
}

#[cfg(test)]
mod image_viewer_tests {
    use super::{chrome_label, image_rectangle};

    #[test]
    fn viewport_reserves_chrome_and_uses_all_available_width() {
        assert_eq!(image_rectangle(120, 40).as_deref(), Some("120x38@0x1"));
        assert_eq!(image_rectangle(40, 12).as_deref(), Some("40x10@0x1"));
    }

    #[test]
    fn filename_chrome_respects_cell_width_and_strips_control_codes() {
        assert_eq!(chrome_label("A界B", 3), "A界");
        assert_eq!(chrome_label("bad\x1b[2Jfile.png", 40), "bad[2Jfile.png");
        assert_eq!(chrome_label("a\nb.png", 40), "ab.png");
    }

    #[test]
    fn too_small_for_image_returns_none() {
        assert_eq!(image_rectangle(0, 30), None);
        assert_eq!(image_rectangle(80, 2), None);
    }
}
