use crate::{components::picker, util::*};
use anyhow::{bail, ensure, Context, Result};
use skim::prelude::{ItemPreview, PreviewContext, SkimItem};
use std::borrow::Cow;
use std::env;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};
use unicode_width::UnicodeWidthStr;

const MAX_BYTES: usize = 1024 * 1024;
const MAX_HISTORY_BYTES: usize = 4 * MAX_BYTES;
const MAX_ENTRIES: usize = 50;
// JSON can expand a single byte into a six-byte escape.
const MAX_FILE_BYTES: usize = 6 * MAX_HISTORY_BYTES + 4 * MAX_ENTRIES + 2;
const USAGE: &str = "Usage: zellij-clipboard copy|read|clear [--session SESSION]";

struct Buffer {
    legacy: PathBuf,
    history: PathBuf,
    lock: PathBuf,
}

impl Buffer {
    fn new(session: &str) -> Result<Self> {
        ensure!(
            !session.is_empty(),
            "Run inside Zellij or specify --session"
        );
        let base = env::var_os("XDG_RUNTIME_DIR")
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(env::temp_dir);
        let directory = base.join(format!("zellij-clipboard-{}", unsafe { libc::getuid() }));
        private_dir(&directory)?;
        Ok(Self::at(directory.join(hash(session))))
    }

    fn at(legacy: PathBuf) -> Self {
        Self {
            history: legacy.with_extension("history.json"),
            lock: legacy.with_extension("lock"),
            legacy,
        }
    }

    fn lock(&self) -> Result<Lock> {
        Lock::acquire(&self.lock, Instant::now() + Duration::from_secs(1))
    }

    fn load(&self) -> Result<Vec<String>> {
        if let Some(data) = read_private(&self.history, MAX_FILE_BYTES)? {
            decode_history(&data)
        } else {
            // An existing single yank becomes the first history entry on
            // upgrade. Keep reading it until the first successful new copy.
            read_private(&self.legacy, MAX_BYTES)?
                .map(String::from_utf8)
                .transpose()
                .map(|entry| entry.into_iter().collect())
                .map_err(Into::into)
        }
    }

    fn copy(&self, text: String) -> Result<()> {
        let _lock = self.lock()?;
        let mut entries = self.load()?;
        record(&mut entries, text);
        atomic_write(&self.history, &serde_json::to_vec(&entries)?)?;
        remove_if_present(&self.legacy)?;
        Ok(())
    }

    fn clear(&self) -> Result<()> {
        let _lock = self.lock()?;
        // Remove the fallback first, so it cannot reappear after clear.
        remove_if_present(&self.legacy)?;
        remove_if_present(&self.history)
    }
}

fn remove_if_present(path: &Path) -> Result<()> {
    match fs::remove_file(path) {
        Ok(()) => Ok(()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

fn read_private(path: &Path, limit: usize) -> Result<Option<Vec<u8>>> {
    let file = match OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
    {
        Ok(file) => file,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error).context("Cannot read the private copy buffer"),
    };
    let info = file.metadata()?;
    ensure!(
        info.is_file() && info.uid() == unsafe { libc::getuid() } && info.mode() & 0o077 == 0,
        "The copy buffer must be a private regular file"
    );
    let mut data = Vec::new();
    file.take(limit as u64 + 1).read_to_end(&mut data)?;
    ensure!(
        data.len() <= limit,
        "The copy buffer exceeds its size limit"
    );
    Ok(Some(data))
}

fn decode_history(data: &[u8]) -> Result<Vec<String>> {
    let entries: Vec<String> = serde_json::from_slice(data)?;
    ensure!(
        entries.len() <= MAX_ENTRIES
            && entries.iter().all(|entry| entry.len() <= MAX_BYTES)
            && entries.iter().map(String::len).sum::<usize>() <= MAX_HISTORY_BYTES,
        "The copy history exceeds its size limit"
    );
    Ok(entries)
}

fn record(entries: &mut Vec<String>, text: String) {
    entries.retain(|entry| entry != &text);
    entries.insert(0, text);
    let mut bytes = 0;
    let retained = entries
        .iter()
        .take(MAX_ENTRIES)
        .take_while(|entry| {
            bytes += entry.len();
            bytes <= MAX_HISTORY_BYTES
        })
        .count();
    entries.truncate(retained);
}

fn validate_paste(text: &str) -> Result<()> {
    ensure!(
        !text.chars().any(|c| {
            (c < ' ' && !matches!(c, '\t' | '\n' | '\r')) || ('\u{7f}'..'\u{a0}').contains(&c)
        }),
        "The selection contains terminal control characters; paste was cancelled"
    );
    Ok(())
}

#[derive(Clone)]
struct Yank {
    text: String,
    search: String,
    search_width: usize,
    multiline: bool,
}

impl Yank {
    fn new(text: String) -> Self {
        let search = label(&text);
        let search_width = UnicodeWidthStr::width(search.as_str());
        let multiline = text.lines().nth(1).is_some();
        Self {
            text,
            search,
            search_width,
            multiline,
        }
    }

    fn needs_preview(&self, width: usize) -> bool {
        self.multiline || self.search_width > width
    }
}

impl SkimItem for Yank {
    fn text(&self) -> Cow<'_, str> {
        Cow::Borrowed(&self.search)
    }

    fn preview(&self, _context: PreviewContext<'_>) -> ItemPreview {
        // Preview is presentation only: terminal control characters never
        // reach the renderer, and the preview is never used for paste.
        ItemPreview::Text(
            self.text
                .chars()
                .map(|c| {
                    if matches!(c, '\n' | '\t') || printable(c) {
                        c
                    } else {
                        ' '
                    }
                })
                .collect(),
        )
    }
}

pub(crate) fn pick(session: &str) -> Result<Option<String>> {
    let buffer = Buffer::new(session)?;
    let entries = {
        let _lock = buffer.lock()?;
        buffer.load()?
    };
    if entries.is_empty() {
        bail!("The session buffer is empty; copy a selection first");
    }
    // Skim owns an immutable in-memory snapshot of the candidates, including
    // the original bytes, for the duration of this selection.
    let Some(yank) = picker::choose(
        "Clipboard history",
        entries.into_iter().map(Yank::new),
        "down:30%:wrap",
        Yank::needs_preview,
    )?
    else {
        return Ok(None);
    };
    validate_paste(&yank.text)?;
    Ok(Some(yank.text))
}

pub fn main(args: &[String]) -> Result<()> {
    let (action, rest) = args.split_first().context(USAGE)?;
    let selected = match rest {
        [] => session()?,
        [flag, value] if flag == "--session" => value.clone(),
        [option] if option.starts_with("--session=") => option[10..].to_owned(),
        _ => bail!("{USAGE}"),
    };
    let buffer = Buffer::new(&selected)?;
    match action.as_str() {
        "clear" => buffer.clear()?,
        "copy" => {
            let mut data = Vec::new();
            std::io::stdin()
                .take(MAX_BYTES as u64 + 1)
                .read_to_end(&mut data)?;
            ensure!(
                data.len() <= MAX_BYTES,
                "The selection exceeds the 1 MiB copy-buffer limit"
            );
            buffer.copy(String::from_utf8(data)?)?;
        }
        "read" => {
            let _lock = buffer.lock()?;
            let entries = buffer.load()?;
            let text = entries
                .first()
                .context("The session buffer is empty or unavailable; copy a selection first")?;
            validate_paste(text)?;
            std::io::stdout().write_all(text.as_bytes())?;
        }
        _ => bail!("{USAGE}"),
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn migrates_and_deduplicates_without_losing_literal_text() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let buffer = Buffer::at(dir.path().join("buffer"));
        let first = "α\nsecond line\t ";
        atomic_write(&buffer.legacy, first.as_bytes())?;
        assert_eq!(buffer.load()?, [first]);
        buffer.copy("new".into())?;
        buffer.copy(first.into())?;
        assert_eq!(buffer.load()?, [first, "new"]);
        assert!(!buffer.legacy.exists());
        buffer.clear()?;
        assert!(buffer.load()?.is_empty());
        Ok(())
    }

    #[test]
    fn history_is_bounded_by_count_and_bytes() {
        let mut entries = Vec::new();
        for index in 0..60 {
            record(&mut entries, index.to_string());
        }
        assert_eq!(entries.len(), MAX_ENTRIES);
        assert_eq!(entries.first().unwrap(), "59");
        assert_eq!(entries.last().unwrap(), "10");
        for c in ['a', 'b', 'c', 'd', 'e'] {
            record(&mut entries, c.to_string().repeat(MAX_BYTES));
        }
        assert_eq!(entries.len(), 4);
        assert!(entries[0].starts_with('e') && entries[3].starts_with('b'));
    }

    #[test]
    fn preview_is_reserved_for_multiline_or_truncated_yanks() {
        assert!(!Yank::new("short".into()).needs_preview(5));
        assert!(!Yank::new("short\n".into()).needs_preview(6));
        assert!(Yank::new("short".into()).needs_preview(4));
        assert!(Yank::new("one\ntwo".into()).needs_preview(80));
        assert!(Yank::new("界界界".into()).needs_preview(5));
        assert!(!Yank::new("界界界".into()).needs_preview(6));
    }

    #[test]
    fn refuses_control_sequences_without_modifying_literal_yanks() {
        assert!(validate_paste("α\n\ttext\r\n").is_ok());
        assert!(validate_paste("bad\x1b[201~").is_err());
        assert!(validate_paste("bad\x07").is_err());
    }
}
