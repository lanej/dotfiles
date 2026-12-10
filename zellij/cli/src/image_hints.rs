//! The Kitty picker uses the original client's terminal connection, including across SSH.
use crate::context::Session;
use crate::file_routes::{self, Target};
use crate::util::{
    atomic_write, flag, hash, native, nonce, number, origin_id, pane_id, private_dir, session,
    snapshot, state, text, Lock,
};
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::fs;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::os::fd::{AsFd, AsRawFd};
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::process::Command;
use std::time::{Duration, Instant};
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
        "dotfiles-hints-v3://{ticket}/{}/{}/{}/{}/{}/{}",
        number(pane, "pane_content_x")?,
        number(pane, "pane_content_y")?,
        number(pane, "pane_content_columns")?,
        number(pane, "pane_content_rows")?,
        number(receiver, "pane_content_x")?,
        number(receiver, "pane_content_y")?
    );
    let raw = RawInput::enter()?;
    show_marker(&marker)?;
    // Consume exactly one byte before poll, even if the reply is already in the tty.
    let mut tty = std::fs::File::from(io::stdin().as_fd().try_clone_to_owned()?);
    let mut ack = [0; 1];
    if tty.read(&mut ack)? != 1 || ack != *b"!" {
        return Ok(());
    }
    let mut input = BufReader::new(tty);
    let mut sequence = 0;
    let reply = loop {
        let mut descriptor = libc::pollfd {
            fd: input.get_ref().as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        };
        // Release a disconnected picker's pane, including over a surviving SSH connection.
        if input.buffer().is_empty() && unsafe { libc::poll(&mut descriptor, 1, 300_000) } <= 0 {
            return Ok(());
        }
        let Some(frame) = read_frame(&mut input)? else {
            return Ok(());
        };
        let request = frame
            .strip_prefix(&ticket)
            .context("This hint belongs to a different picker")?;
        if let Some(batch) = request.strip_prefix('?') {
            let targets: Vec<Target> = serde_json::from_slice(&URL_SAFE_NO_PAD.decode(batch)?)?;
            ensure!(
                (1..=128).contains(&targets.len()),
                "Invalid file validation batch size"
            );
            server.validate(&session)?;
            file_routes::source_pane(&session, origin, pane)?;
            let results: String = targets
                .iter()
                .map(|target| {
                    if file_routes::resolve(target, cwd).is_ok() {
                        '1'
                    } else {
                        '0'
                    }
                })
                .collect();
            sequence += 1;
            show_marker(&format!("{marker}/{sequence}/{results}"))?;
        } else if request.is_empty() {
            return Ok(());
        } else {
            break request.to_owned();
        }
    };
    drop(raw);
    if let Err(error) = server
        .validate(&session)
        .and_then(|()| open(&session, origin, pane, cwd, &reply))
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

fn show_marker(marker: &str) -> Result<()> {
    // Keep the cursor over the OSC 8 link, which Kitty checks before sending input.
    print!("\x1b[H\x1b]8;;{marker}\x1b\\Choose a link or file\x1b]8;;\x1b\\\r");
    io::stdout().flush()?;
    Ok(())
}

fn read_frame(input: &mut impl BufRead) -> Result<Option<String>> {
    let mut reply = Vec::new();
    let mut limited = input.take(16 * 1024);
    // The period ends the frame and cannot occur in URL-safe base64.
    loop {
        let bytes = limited.fill_buf()?;
        let end = bytes.iter().position(|byte| matches!(byte, b'.' | 3 | 27));
        if let Some(end) = end {
            if bytes[end] != b'.' {
                return Ok(None);
            }
            reply.extend_from_slice(&bytes[..end]);
            limited.consume(end + 1);
            return Ok(Some(String::from_utf8(reply)?));
        }
        if bytes.is_empty() {
            return Ok(None);
        }
        reply.extend_from_slice(bytes);
        let count = bytes.len();
        limited.consume(count);
    }
}

fn open(session: &str, origin: u64, pane: &Value, cwd: &Path, reply: &str) -> Result<()> {
    let target: Target = serde_json::from_slice(&URL_SAFE_NO_PAD.decode(reply)?)?;
    file_routes::source_pane(session, origin, pane)?;
    file_routes::open(session, origin, pane, cwd, target)
}

#[derive(Deserialize, PartialEq, Serialize)]
pub(crate) struct Image {
    path: String,
    viewer: String,
    kitty: bool,
    revision: String,
}

impl Image {
    pub(crate) fn new(path: &Path) -> Result<Self> {
        ensure!(path.is_file(), "Image path must be a file");
        let search = std::env::var_os("PATH").unwrap_or_default();
        // Pass the caller's viewer to the pane, since the server may have a different PATH.
        for program in ["kitten", "kitty"] {
            for directory in std::env::split_paths(&search) {
                let viewer = directory.join(program);
                if fs::metadata(&viewer)
                    .is_ok_and(|info| info.is_file() && info.permissions().mode() & 0o111 != 0)
                {
                    return Ok(Self {
                        path: path.to_str().context("Image path must be UTF-8")?.into(),
                        viewer: viewer
                            .canonicalize()?
                            .into_os_string()
                            .into_string()
                            .map_err(|_| anyhow::anyhow!("Viewer path must be UTF-8"))?,
                        kitty: program == "kitty",
                        revision: nonce()?,
                    });
                }
            }
        }
        anyhow::bail!("Image viewer unavailable: install kitten or kitty on this host")
    }
}

pub fn show(
    server: &Session,
    tab: u64,
    image: Image,
    create: impl FnOnce(&str) -> Result<String>,
) -> Result<String> {
    let directory = state("dotfiles/zellij/image-previews")?;
    private_dir(&directory)?;
    let key = hash(&format!("{}:{tab}", server.identity));
    let slot = directory.join(format!("{key}.json"));
    let slot_name = slot.to_str().context("Preview state path must be UTF-8")?;
    let _lock = Lock::acquire(
        &directory.join(format!("{key}.lock")),
        Instant::now() + Duration::from_secs(5),
    )?;
    let panes = crate::panes::query(server, "panes")?;
    let command_suffix = format!("image-view --slot {slot_name}");
    let preview = panes.iter().find(|pane| {
        pane["tab_id"] == tab
            && !flag(pane, "is_plugin")
            && !flag(pane, "exited")
            && pane["terminal_command"]
                .as_str()
                .is_some_and(|command| command.ends_with(&command_suffix))
    });
    server.validate(&server.session)?;
    // A new revision also repaints a file regenerated at the same path.
    atomic_write(&slot, &serde_json::to_vec(&image)?)?;
    if let Some(pane) = preview {
        return Ok(format!("terminal_{}", number(pane, "id")?));
    }
    create(slot_name)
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

fn render_image(image: &Image, columns: u16, rows: u16) -> Result<()> {
    let path = image.path.as_str();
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
        let mut viewer = Command::new(&image.viewer);
        if image.kitty {
            viewer.arg("+kitten");
        }
        let status = viewer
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
    preview(Image::new(Path::new(path))?, None)
}

pub fn view_slot(slot: &str) -> Result<()> {
    let slot = Path::new(slot);
    preview(serde_json::from_slice(&fs::read(slot)?)?, Some(slot))
}

fn preview(mut image: Image, slot: Option<&Path>) -> Result<()> {
    ensure!(
        unsafe { libc::isatty(0) } == 1,
        "Image preview requires a terminal"
    );
    let _terminal = PreviewTerminal::enter()?;
    let mut last_dimensions = None;
    let mut stdin = io::stdin();
    let mut buffer = [0u8; 32];
    loop {
        if let Some(slot) = slot {
            let next: Image = serde_json::from_slice(&fs::read(slot)?)?;
            if image != next {
                image = next;
                last_dimensions = None;
            }
        }
        let dimensions = terminal_dimensions()?;
        if last_dimensions != Some(dimensions) {
            if let Err(error) = render_image(&image, dimensions.0, dimensions.1) {
                if slot.is_none() {
                    return Err(error);
                }
                let label = chrome_label(
                    &format!("Cannot display image: {error:#}"),
                    dimensions.0.into(),
                );
                print!("\x1b[2J\x1b[H{label}");
                io::stdout().flush()?;
            }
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
