//! The Kitty picker uses the original client's terminal connection, including across SSH.
use crate::context::Session;
use crate::file_routes::{self, Target};
use crate::util::{
    atomic_write, flag, hash, native, nonce, number, origin_id, pane_id, private_dir, session,
    snapshot, state, Lock,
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
use std::time::{Duration, Instant};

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
    let cwd = file_routes::source_directory(pane)?;
    let ticket = nonce()?;
    let marker = format!(
        "dotfiles-hints-v4://{ticket}/{}/{}/{}/{}/{}/{}",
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
        if let Some(batch) = request.strip_prefix('~') {
            let candidates: Vec<crate::hint_recovery::Candidate> =
                serde_json::from_slice(&URL_SAFE_NO_PAD.decode(batch)?)?;
            ensure!(
                (1..=16).contains(&candidates.len()),
                "Invalid recovery batch"
            );
            server.validate(&session)?;
            let current = file_routes::source_pane(&session, origin, pane)?;
            let results =
                crate::hint_recovery::recover(&session, &current, cwd.as_deref(), &candidates)
                    .unwrap_or_else(|_| (0..candidates.len()).map(|_| None).collect());
            server.validate(&session)?;
            file_routes::source_pane(&session, origin, pane)?;
            let mut encoded = URL_SAFE_NO_PAD.encode(serde_json::to_vec(&results)?);
            if encoded.len() > 12 * 1024 {
                encoded = URL_SAFE_NO_PAD
                    .encode(serde_json::to_vec(&vec![Value::Null; candidates.len()])?);
            }
            sequence += 1;
            show_marker(&format!("{marker}/{sequence}/r{encoded}"))?;
        } else if let Some(batch) = request.strip_prefix('?') {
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
                    if file_routes::resolve(target, cwd.as_deref()).is_ok() {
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
        .and_then(|()| open(&session, origin, pane, cwd.as_deref(), &reply))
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

fn open(session: &str, origin: u64, pane: &Value, cwd: Option<&Path>, reply: &str) -> Result<()> {
    let target: Target = serde_json::from_slice(&URL_SAFE_NO_PAD.decode(reply)?)?;
    file_routes::source_pane(session, origin, pane)?;
    file_routes::open(session, origin, pane, cwd, target)
}

#[derive(Deserialize, PartialEq, Serialize)]
pub(crate) enum Renderer {
    Kitten,
    Kitty,
    Rasterminal,
}

#[derive(Deserialize, PartialEq, Serialize)]
pub(crate) struct Preview {
    pub(crate) path: String,
    pub(crate) viewer: String,
    pub(crate) renderer: Renderer,
    revision: String,
}

impl Preview {
    pub(crate) fn new(path: &Path, model: bool) -> Result<Self> {
        ensure!(path.is_file(), "Preview path must be a file");
        let search = std::env::var_os("PATH").unwrap_or_default();
        // Pass the caller's viewer to the pane, since the server may have a different PATH.
        let programs: &[&str] = if model {
            &["rasterminal"]
        } else {
            &["kitten", "kitty"]
        };
        for &program in programs {
            for directory in std::env::split_paths(&search) {
                let viewer = directory.join(program);
                if fs::metadata(&viewer)
                    .is_ok_and(|info| info.is_file() && info.permissions().mode() & 0o111 != 0)
                {
                    return Ok(Self {
                        path: path.to_str().context("Preview path must be UTF-8")?.into(),
                        viewer: viewer
                            .canonicalize()?
                            .into_os_string()
                            .into_string()
                            .map_err(|_| anyhow::anyhow!("Viewer path must be UTF-8"))?,
                        renderer: match program {
                            "kitty" => Renderer::Kitty,
                            "kitten" => Renderer::Kitten,
                            _ => Renderer::Rasterminal,
                        },
                        revision: nonce()?,
                    });
                }
            }
        }
        if model {
            anyhow::bail!("3D viewer unavailable: install rasterminal on this host");
        }
        anyhow::bail!("Image viewer unavailable: install kitten or kitty on this host")
    }
}

pub fn show(
    server: &Session,
    tab: u64,
    preview: Preview,
    create: impl FnOnce(&str) -> Result<String>,
) -> Result<String> {
    let directory = state("dotfiles/zellij/previews")?;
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
    let existing = panes.iter().find(|pane| {
        pane["tab_id"] == tab
            && !flag(pane, "is_plugin")
            && !flag(pane, "exited")
            && pane["terminal_command"]
                .as_str()
                .is_some_and(|command| command.ends_with(&command_suffix))
    });
    server.validate(&server.session)?;
    // A new revision also repaints a file regenerated at the same path.
    atomic_write(&slot, &serde_json::to_vec(&preview)?)?;
    if let Some(pane) = existing {
        return Ok(format!("terminal_{}", number(pane, "id")?));
    }
    create(slot_name)
}

pub fn view(path: &str) -> Result<()> {
    let path = Path::new(path).canonicalize()?;
    crate::image_view::view(file_routes::preview(&path)?, None)
}

pub fn view_slot(slot: &str) -> Result<()> {
    let slot = Path::new(slot);
    crate::image_view::view(serde_json::from_slice(&fs::read(slot)?)?, Some(slot))
}
