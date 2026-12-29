use crate::{picker, util::*};
use anyhow::{bail, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashSet;
use std::env;
use std::fs;
use std::io::Read;
use std::path::PathBuf;
use std::time::{Duration, Instant};
const LIMIT: usize = 500;
const MAX_BYTES: u64 = 2 * 1024 * 1024;
const ATTENTION_TIMEOUT: Duration = Duration::from_secs(2);
#[derive(Clone, Copy, Debug, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Level {
    Info,
    Success,
    Warn,
    Error,
}
#[allow(dead_code)]
mod glyphs {
    include!("../../../design-system/generated/zellij-states.rs");
}

impl Level {
    fn glyph(self) -> (&'static str, &'static str) {
        match self {
            Self::Info => (glyphs::INFO, glyphs::INFO_RGB),
            Self::Success => (glyphs::SUCCEEDED, glyphs::SUCCESS_RGB),
            Self::Warn => (glyphs::WARNING, glyphs::WARNING_RGB),
            Self::Error => (glyphs::ERROR, glyphs::ERROR_RGB),
        }
    }
}
#[derive(Clone, Deserialize, Serialize)]
struct Notice {
    id: String,
    session: String,
    pane_id: String,
    title: String,
    message: String,
    level: Level,
    time_ms: u64,
    #[serde(default)]
    server_pid: Option<u64>,
    #[serde(default)]
    pane_pid: Option<u64>,
}
#[derive(Deserialize, Serialize)]
struct InboxEntry {
    notice: Notice,
    live_identity: Option<Value>,
}

fn pending_entry(session: &str, identity: &Value, pane: &Value) -> Option<InboxEntry> {
    let attention = &pane["attention"];
    if flag(pane, "is_plugin") || flag(pane, "is_suppressed") || !attention["muted"].is_null() {
        return None;
    }
    let status = attention["status"].as_str()?;
    // Native "seen" records visibility. A live question still needs an answer
    // when another split has focus.
    if status != "NeedsYou" && flag(attention, "seen") {
        return None;
    }
    let (status, level) = match status {
        "NeedsYou" => ("needs_you", Level::Warn),
        "Failed" => ("failed", Level::Error),
        "Done" => ("done", Level::Success),
        "Quiet" => ("quiet", Level::Info),
        "NewOutput" => ("new_output", Level::Info),
        _ => return None,
    };
    let pane_id = format!("terminal_{}", u32::try_from(pane["id"].as_u64()?).ok()?);
    let time_ms = attention["since_ms"].as_u64()?;
    let detail = &attention["detail"];
    let title = detail["title"]
        .as_str()
        .or_else(|| pane["title"].as_str())
        .and_then(lane_zellij_protocol::titles::pane_label)
        .unwrap_or_else(|| {
            pane["tab_name"]
                .as_str()
                .unwrap_or("Pane activity")
                .to_owned()
        });
    Some(InboxEntry {
        notice: Notice {
            // The journal's automatic IDs prefix this key with the server PID.
            id: format!("{session}:{pane_id}:{status}:{time_ms}"),
            session: session.to_owned(),
            pane_id,
            title: clean(&title, 120),
            message: clean(
                detail["body"]
                    .as_str()
                    .or_else(|| attention["text"].as_str())
                    .unwrap_or_default(),
                512,
            ),
            level,
            time_ms,
            server_pid: None,
            pane_pid: None,
        },
        live_identity: Some(identity.clone()),
    })
}

fn pending_entries(origin: &str) -> (Vec<InboxEntry>, bool) {
    let mut sessions = vec![origin.to_owned()];
    let mut complete = true;
    match picker::session_names() {
        Ok(names) => sessions.extend(names.into_iter().filter(|name| name != origin)),
        Err(_) => complete = false,
    }
    let deadline = Instant::now() + ATTENTION_TIMEOUT;
    let mut entries = Vec::new();
    for name in sessions {
        if Instant::now() >= deadline {
            complete = false;
            break;
        }
        let rows = picker::PickerSession::resolve(&name).and_then(|target| {
            let panes = target.panes_until(
                false,
                deadline.min(Instant::now() + Duration::from_millis(500)),
            )?;
            Ok(panes
                .iter()
                .filter_map(|pane| pending_entry(&name, target.identity(), pane))
                .collect::<Vec<_>>())
        });
        match rows {
            Ok(rows) => entries.extend(rows),
            Err(_) => complete = false,
        }
    }
    entries.sort_by_key(|entry| {
        let urgent = matches!(entry.notice.level, Level::Warn | Level::Error);
        std::cmp::Reverse((urgent, entry.notice.time_ms))
    });
    (entries, complete)
}

fn state_dir() -> Result<PathBuf> {
    Ok(env::var_os("XDG_STATE_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .unwrap_or(home()?.join(".local/state"))
        .join("dotfiles/zellij"))
}
fn read_history() -> Result<Vec<Notice>> {
    let path = state_dir()?.join("notifications.json");
    let file = match fs::File::open(&path) {
        Ok(file) => file,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Ok(vec![]),
        Err(e) => return Err(e.into()),
    };
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > MAX_BYTES {
        bail!("Notification history exceeds its size limit");
    }
    let rows: Vec<Notice> = serde_json::from_slice(&bytes)?;
    if rows.iter().any(|r| r.time_ms > 253402300799000) {
        bail!("Notification history contains an invalid record");
    }
    Ok(rows)
}
fn record(payload: &str) -> Result<()> {
    if payload.len() > 128 * 1024 {
        bail!("Notification batch is too large");
    }
    let batch: Vec<Value> = serde_json::from_str(payload)?;
    if batch.len() > 64 {
        bail!("Expected at most 64 notifications");
    }
    let dir = state_dir()?;
    private_dir(&dir)?;
    let _lock = Lock::acquire(
        &dir.join("notifications.lock"),
        Instant::now() + Duration::from_secs(5),
    )?;
    let mut rows = read_history()?;
    let mut known: HashSet<_> = rows.iter().map(|r| r.id.clone()).collect();
    let mut changed = false;
    for value in batch {
        let level: Level = serde_json::from_value(value["level"].clone())?;
        if !value.is_object() {
            bail!("Invalid notification");
        }
        let field = |key: &str, size| {
            clean(
                value
                    .get(key)
                    .map(|v| {
                        v.as_str()
                            .map(str::to_owned)
                            .unwrap_or_else(|| v.to_string())
                    })
                    .unwrap_or_default()
                    .as_str(),
                size,
            )
        };
        let id = field("id", 1024);
        if id.is_empty() || !known.insert(id.clone()) {
            continue;
        }
        let integer = |key: &str| {
            value
                .get(key)
                .and_then(Value::as_u64)
                .filter(|n| *n <= i64::MAX as u64)
        };
        let time_ms = integer("time_ms")
            .filter(|n| *n != 0)
            .unwrap_or_else(now_ms);
        if time_ms > 253402300799000 {
            bail!("Notification time is out of range");
        }
        rows.push(Notice {
            id,
            session: field("session", 256),
            pane_id: field("pane_id", 32),
            title: field("title", 120),
            message: field("message", 512),
            level,
            time_ms,
            server_pid: integer("server_pid"),
            pane_pid: integer("pane_pid"),
        });
        changed = true;
    }
    if !changed {
        return Ok(());
    }
    rows.sort_by_key(|r| r.time_ms);
    if rows.len() > LIMIT {
        rows.drain(..rows.len() - LIMIT);
    }
    let mut encoded = serde_json::to_vec(&rows)?;
    while encoded.len() as u64 >= MAX_BYTES && !rows.is_empty() {
        rows.remove(0);
        encoded = serde_json::to_vec(&rows)?;
    }
    encoded.push(b'\n');
    atomic_write(&dir.join("notifications.json"), &encoded)
}
#[derive(Debug)]
struct UnavailableSource(&'static str);

impl std::fmt::Display for UnavailableSource {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(self.0)
    }
}

impl std::error::Error for UnavailableSource {}

fn validate_source(row: &Notice) -> Result<()> {
    if row.pane_pid.is_none()
        || !row
            .pane_id
            .strip_prefix("terminal_")
            .is_some_and(|s| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()))
    {
        bail!(UnavailableSource(
            "This notification has no live source pane"
        ));
    }
    let reply = status_pipe(
        &row.session,
        "lane-notification-validate",
        &serde_json::to_value(row)?,
    )?;
    if reply.lines().any(|line| line == "valid") {
        return Ok(());
    }
    if reply.lines().any(|line| line == "stale") {
        bail!(UnavailableSource("The source pane closed or changed"));
    }
    bail!("Could not verify the source pane")
}
impl InboxEntry {
    fn validate_source(&self) -> Result<()> {
        let Some(identity) = &self.live_identity else {
            return validate_source(&self.notice);
        };
        let row = &self.notice;
        let pane_id = row
            .pane_id
            .strip_prefix("terminal_")
            .context("Missing source pane")?
            .parse::<u64>()?;
        let target = picker::PickerSession::resolve(&row.session)?;
        anyhow::ensure!(
            target.identity() == identity,
            UnavailableSource("The source session changed")
        );
        let panes = target.panes_until(false, Instant::now() + ATTENTION_TIMEOUT)?;
        anyhow::ensure!(
            panes.iter().any(|pane| pane["id"].as_u64() == Some(pane_id)
                && !flag(pane, "is_plugin")
                && !flag(pane, "is_suppressed")),
            UnavailableSource("The source pane is unavailable")
        );
        target.validate()
    }

    fn preview(&self) -> Result<String> {
        let row = &self.notice;
        if row.pane_id.is_empty() {
            return Ok(format!("{}\n\n{}", row.title, row.message));
        }
        self.validate_source()?;
        let content = target_session(&row.session)?.client()?.dump(
            row.pane_id
                .strip_prefix("terminal_")
                .context("Invalid pane")?
                .parse()?,
            true,
            false,
        )?;
        self.validate_source()?;
        Ok(content)
    }
}

fn print_preview(result: Result<String>) {
    println!(
        "{}",
        result.as_deref().unwrap_or("Pane unavailable").trim_end()
    );
}

fn show(id: &str) -> Result<()> {
    let row = read_history()?.into_iter().find(|row| row.id == id);
    print_preview(row.context("Missing notice").and_then(|notice| {
        InboxEntry {
            notice,
            live_identity: None,
        }
        .preview()
    }));
    Ok(())
}

fn preview(path: &str, index: &str) -> Result<()> {
    let entries: Vec<InboxEntry> = serde_json::from_reader(fs::File::open(path)?)?;
    let index = index.parse::<usize>()?;
    let result = entries
        .get(index)
        .context("Missing inbox item")
        .and_then(|entry| {
            let mut content = entry.preview()?;
            if entry.live_identity.is_some()
                && session().as_deref().ok() != Some(entry.notice.session.as_str())
            {
                let name = clean(&entry.notice.session, 256);
                content.insert_str(0, &format!("Session: {name}\n"));
            }
            Ok(content)
        });
    print_preview(result);
    Ok(())
}

fn jump(entry: &InboxEntry) -> Result<()> {
    let origin = session()?;
    entry.validate_source()?;
    let row = &entry.notice;
    let id = row
        .pane_id
        .strip_prefix("terminal_")
        .context("Invalid pane")?
        .parse()?;
    let target = target_session(&origin)?;
    let client = target.client()?;
    if row.session == origin {
        client.focus(id)?;
    } else {
        client.switch_to(&row.session, Some(id))?;
    }
    Ok(())
}
fn stamp(ms: u64, format: &str) -> String {
    let time = (ms / 1000) as libc::time_t;
    let mut tm = std::mem::MaybeUninit::<libc::tm>::uninit();
    // SAFETY: localtime_r initializes tm; strftime writes within the fixed buffer.
    unsafe {
        if libc::localtime_r(&time, tm.as_mut_ptr()).is_null() {
            return String::new();
        }
        let mut out = [0u8; 64];
        let Ok(format) = std::ffi::CString::new(format) else {
            return String::new();
        };
        let n = libc::strftime(
            out.as_mut_ptr().cast(),
            out.len(),
            format.as_ptr(),
            tm.as_ptr(),
        );
        String::from_utf8_lossy(&out[..n]).into_owned()
    }
}
fn browse(combined: bool) -> Result<()> {
    let origin = combined.then(session).transpose()?;
    let (mut history, history_ready) = match read_history() {
        Ok(rows) => (rows, true),
        Err(_) if combined => (Vec::new(), false),
        Err(error) => return Err(error),
    };
    history.reverse();
    let (mut entries, attention_ready) = origin
        .as_deref()
        .map(pending_entries)
        .unwrap_or((Vec::new(), true));
    let pending_ids: HashSet<_> = entries
        .iter()
        .map(|entry| entry.notice.id.as_str())
        .collect();
    history.retain(|row| {
        !row.id.split_once(':').is_some_and(|(server, key)| {
            row.server_pid
                .is_some_and(|pid| server.parse::<u64>() == Ok(pid))
                && pending_ids.contains(key)
        })
    });
    entries.extend(history.into_iter().map(|notice| InboxEntry {
        notice,
        live_identity: None,
    }));
    let rows: Vec<_> = entries.iter().map(|entry| &entry.notice).collect();
    let dates: HashSet<_> = rows.iter().map(|r| stamp(r.time_ms, "%Y-%m-%d")).collect();
    let times: HashSet<_> = rows.iter().map(|r| stamp(r.time_ms, "%H:%M")).collect();
    let years: HashSet<_> = rows.iter().map(|r| stamp(r.time_ms, "%Y")).collect();
    let format = if dates.len() > 1 {
        if years.len() > 1 {
            "%Y-%m-%d %H:%M"
        } else {
            "%m-%d %H:%M"
        }
    } else if times.len() > 1 {
        "%H:%M"
    } else {
        ""
    };
    let generated = regex::Regex::new(r"^(?:Pane #[0-9]+|(?:terminal|plugin)_[0-9]+)$")?;
    let mut input = Vec::with_capacity(entries.len());
    for (index, entry) in entries.iter().enumerate() {
        let row = &entry.notice;
        let time = stamp(row.time_ms, format);
        let prefix = if time.is_empty() {
            String::new()
        } else {
            format!("{time}  ")
        };
        let (glyph, color) = row.level.glyph();
        let message = match (row.level, row.message.as_str()) {
            (Level::Warn, "has a question") => "question",
            (_, message) => message,
        };
        let title = if generated.is_match(&row.title) {
            ""
        } else {
            &row.title
        };
        let summary = if title.is_empty() {
            message.to_owned()
        } else if message.is_empty() {
            title.to_owned()
        } else {
            format!("{title} — {message}")
        };
        let pending = if entry.live_identity.is_some() {
            "Pending  "
        } else {
            ""
        };
        let source =
            if entry.live_identity.is_some() && origin.as_deref() != Some(row.session.as_str()) {
                format!("  ·  {}", clean(&row.session, 80))
            } else {
                String::new()
            };
        input.push(format!(
            "{index}\t{pending}{prefix}\x1b[38;2;{color}m{glyph}\x1b[0m{}{source}\n",
            if summary.is_empty() {
                String::new()
            } else {
                format!("  {summary}")
            }
        ));
    }
    let snapshot = tempfile::NamedTempFile::new()?;
    serde_json::to_writer(snapshot.as_file(), &entries)?;
    let mut args = vec![
        "--height=100%".into(),
        "--layout=reverse".into(),
        "--delimiter=\t".into(),
        "--with-nth=2..".into(),
        "--no-sort".into(),
        "--ansi".into(),
        format!("--prompt={}", glyphs::PROMPT),
        "--bind=ctrl-/:toggle-preview".into(),
        "--preview".into(),
        format!(
            "{} preview {} {{1}}",
            helper_command("notify")?,
            quote(&snapshot.path().to_string_lossy())
        ),
        format!(
            "--preview-window={}",
            if rows.is_empty() {
                "hidden"
            } else {
                "right:60%:border-left:wrap:<50(down:60%:border-top:wrap)"
            }
        ),
    ];
    let header = match (attention_ready, history_ready, rows.is_empty()) {
        (false, false, _) => {
            Some("Some live attention and notification history could not be loaded")
        }
        (false, true, _) => Some("Some live attention could not be loaded"),
        (true, false, _) => Some("Notification history could not be loaded"),
        (true, true, true) if combined => Some("No attention or notifications"),
        (true, true, true) => Some("No notifications"),
        _ => None,
    };
    let mut header = header.map(str::to_owned);
    let header_position = args.len();
    loop {
        args.truncate(header_position);
        if let Some(header) = &header {
            args.push(format!("--header={header}"));
        }

        let selected = fzf(&args, input.concat())?.and_then(|index| index.parse::<usize>().ok());
        let entry = selected.and_then(|index| entries.get(index).map(|entry| (index, entry)));
        let Some((index, entry)) = entry.filter(|(_, entry)| !entry.notice.pane_id.is_empty())
        else {
            return Ok(());
        };

        match jump(entry) {
            Err(error) if combined => {
                if error.is::<UnavailableSource>() {
                    input[index].clear();
                }
                header = Some(format!(
                    "Could not open pane · {}",
                    clean(&error.to_string(), 100)
                ));
            }
            result => return result,
        }
    }
}

fn send(args: &[String]) -> Result<()> {
    let mut target = None;
    let mut title = "Notification".to_owned();
    let mut level = "info".to_owned();
    let mut message = None;
    let mut args = args.iter();
    while let Some(arg) = args.next() {
        if arg == "--" {
            let value = args.next().context("Expected a message")?;
            if message.replace(value).is_some() || args.next().is_some() {
                bail!("Expected one message");
            }
            break;
        }
        let (option, inline) = arg
            .split_once('=')
            .map_or((arg.as_str(), None), |(key, value)| (key, Some(value)));
        match option {
            "--session" | "--title" | "--level" => {
                let value = inline
                    .or_else(|| args.next().map(String::as_str))
                    .context("Missing option value")?
                    .to_owned();
                match option {
                    "--session" => target = Some(value),
                    "--title" => title = value,
                    _ => level = value,
                }
            }
            _ if arg.starts_with('-') || message.replace(arg).is_some() => {
                bail!("Expected one message");
            }
            _ => {}
        }
    }

    let message = message.context("Expected a message")?;
    let level: Level = serde_json::from_value(json!(level))?;
    let origin = env::var_os("ZELLIJ").and_then(|_| session().ok());
    let session = match target {
        Some(target) if target.is_empty() => bail!("Expected a session name"),
        Some(target) => target,
        None => origin
            .clone()
            .context("Run inside Zellij or pass --session")?,
    };
    let pane = if origin.as_deref() == Some(session.as_str()) {
        let pane = env::var("ZELLIJ_PANE_ID").unwrap_or_default();
        pane.strip_prefix("terminal_")
            .unwrap_or(&pane)
            .parse::<u64>()
            .ok()
            .map(|id| format!("terminal_{id}"))
            .unwrap_or_default()
    } else {
        String::new()
    };

    let request = nonce()?;
    let reply = status_pipe(
        &session,
        "lane-notification",
        &json!({"id": request, "time_ms": now_ms(), "session": session,
                "pane_id": pane, "level": level, "title": title, "message": message}),
    )?;
    if !reply.lines().any(|line| line == request) {
        bail!("Notification delivery was not acknowledged; update the running Zellij session before retrying");
    }
    Ok(())
}

pub fn main(args: &[String]) -> Result<()> {
    match args {
        [cmd, payload] if cmd == "record" => record(payload),
        [cmd, id] if cmd == "show" => show(id),
        [cmd] if cmd == "list" => {
            println!("{}", serde_json::to_string(&read_history()?)?);
            Ok(())
        }
        [cmd, path, index] if cmd == "preview" => preview(path, index),
        [cmd] if cmd == "history" => browse(false),
        [cmd] if cmd == "inbox" => browse(true),
        [cmd, rest @ ..] if cmd == "send" => send(rest),
        _ => {
            bail!("Usage: zellij-notify send [--session SESSION] [--level LEVEL] [--title TITLE] MESSAGE | inbox | history | list | record JSON | show ID")
        }
    }
}
