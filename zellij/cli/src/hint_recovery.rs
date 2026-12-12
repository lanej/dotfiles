//! Recover only links from the conversation mapped to the live source pane.
use crate::{
    file_routes::{self, Target},
    util,
};
use anyhow::{ensure, Context, Result};
use pulldown_cmark::{Event, Parser, Tag, TagEnd};
use serde::Deserialize;
use serde_json::Value;
use std::{
    collections::BTreeSet,
    fs,
    io::{BufRead, BufReader},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Candidate {
    label: String,
    context: String,
}

fn normalized(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn links(markdown: &str) -> Vec<(String, String, String)> {
    let mut result = Vec::new();
    let mut paragraph = String::new();
    let mut pending = Vec::new();
    let mut active: Option<(String, String)> = None;
    let mut code = false;
    for event in Parser::new(markdown) {
        match event {
            Event::Start(Tag::CodeBlock(_)) => code = true,
            Event::End(TagEnd::CodeBlock) => code = false,
            _ if code => {}
            Event::Start(Tag::Link { dest_url, .. } | Tag::Image { dest_url, .. }) => {
                active = Some((String::new(), dest_url.into_string()));
            }
            Event::End(TagEnd::Link | TagEnd::Image) => {
                if let Some(link) = active.take() {
                    pending.push(link);
                }
            }
            Event::Text(text) | Event::Code(text) => {
                paragraph.push_str(&text);
                if let Some((label, _)) = &mut active {
                    label.push_str(&text);
                }
            }
            Event::SoftBreak | Event::HardBreak => {
                paragraph.push(' ');
                if let Some((label, _)) = &mut active {
                    label.push(' ');
                }
            }
            Event::End(TagEnd::Paragraph | TagEnd::Heading(_) | TagEnd::Item) => {
                for (label, destination) in pending.drain(..) {
                    result.push((normalized(&label), normalized(&paragraph), destination));
                }
                paragraph.clear();
            }
            _ => {}
        }
    }
    result
}

fn transcript(directory: &Path, identity: &str, deadline: Instant) -> Result<PathBuf> {
    let mut stack = vec![directory.to_owned()];
    let mut found = Vec::new();
    let mut count = 0;
    while let Some(directory) = stack.pop() {
        for entry in fs::read_dir(directory)? {
            count += 1;
            ensure!(
                count <= 100_000 && Instant::now() < deadline,
                "Session lookup limit"
            );
            let entry = entry?;
            let kind = entry.file_type()?;
            if kind.is_dir() {
                stack.push(entry.path());
            } else if kind.is_file()
                && entry
                    .file_name()
                    .to_str()
                    .is_some_and(|name| name.ends_with(&format!("-{identity}.jsonl")))
            {
                found.push(entry.path());
            }
        }
    }
    ensure!(found.len() == 1, "Conversation transcript is not unique");
    Ok(found.remove(0))
}

fn mapped_identity(
    directory: &Path,
    session: &str,
    pane: &Value,
    deadline: Instant,
) -> Result<String> {
    let mut identities = Vec::new();
    for (index, entry) in fs::read_dir(directory)?.enumerate() {
        ensure!(
            index < 10_000 && Instant::now() < deadline,
            "Title lookup limit"
        );
        let path = entry?.path();
        if path.extension().is_none_or(|ext| ext != "json") {
            continue;
        }
        ensure!(
            fs::metadata(&path)?.len() <= 64 * 1024,
            "Title record too large"
        );
        let record: Value = serde_json::from_slice(&fs::read(&path)?)?;
        if record["session"] == session && record["pane"] == pane["id"] && record["ended"] != true {
            // Count stale mappings too: never choose between two possible owners.
            ensure!(record["title"] == pane["title"], "Stale Codex pane mapping");
            let id = path
                .file_stem()
                .and_then(|s| s.to_str())
                .context("Invalid identity")?;
            ensure!(
                id.len() == 36
                    && id
                        .bytes()
                        .enumerate()
                        .all(|(i, b)| if [8, 13, 18, 23].contains(&i) {
                            b == b'-'
                        } else {
                            b.is_ascii_hexdigit()
                        }),
                "Invalid conversation ID"
            );
            identities.push(id.to_owned());
        }
    }
    ensure!(identities.len() == 1, "Codex pane mapping is not unique");
    Ok(identities.remove(0))
}

fn resolve_transcript(
    path: &Path,
    identity: &str,
    cwd: &Path,
    candidates: &[Candidate],
    deadline: Instant,
) -> Result<Vec<Option<Target>>> {
    ensure!(
        fs::metadata(path)?.len() <= 64 * 1024 * 1024,
        "Conversation too large"
    );
    let mut lines = BufReader::new(fs::File::open(path)?).lines();
    let meta: Value = serde_json::from_str(&lines.next().context("Empty transcript")??)?;
    ensure!(
        meta["type"] == "session_meta" && meta["payload"]["id"] == identity,
        "Transcript identity mismatch"
    );
    ensure!(
        Path::new(
            meta["payload"]["cwd"]
                .as_str()
                .context("Missing transcript cwd")?
        )
        .canonicalize()?
            == cwd.canonicalize()?,
        "Transcript cwd mismatch"
    );
    let mut matches = vec![BTreeSet::new(); candidates.len()];
    for line in lines {
        ensure!(Instant::now() < deadline, "Conversation lookup timeout");
        let line = line?;
        let Ok(event) = serde_json::from_str::<Value>(&line) else {
            continue;
        };
        if event["type"] != "response_item"
            || event["payload"]["role"] != "assistant"
            || event["payload"]["type"] != "message"
        {
            continue;
        }
        let Some(content) = event["payload"]["content"].as_array() else {
            continue;
        };
        for part in content {
            if part["type"] != "output_text" {
                continue;
            }
            for (label, context, destination) in links(part["text"].as_str().unwrap_or("")) {
                // Absolute local paths are Codex's file-link contract. Reject URLs and relative guesses.
                let destination = destination.as_str();
                if !Path::new(destination).is_absolute() {
                    continue;
                }
                for (i, candidate) in candidates.iter().enumerate() {
                    if normalized(&candidate.label) == label
                        && context.contains(&normalized(&candidate.context))
                    {
                        matches[i].insert(destination.to_owned());
                    }
                }
            }
        }
    }
    Ok(matches
        .into_iter()
        .map(|paths| {
            if paths.len() != 1 {
                return None;
            }
            let destination = paths.into_iter().next()?;
            let target = local_target(&destination)?;
            file_routes::resolve(&target, Some(cwd))
                .ok()
                .map(|_| target)
        })
        .collect())
}

fn local_target(destination: &str) -> Option<Target> {
    if !Path::new(destination).is_absolute() {
        return None;
    }
    let mut target = Target {
        path: destination.into(),
        ..Target::default()
    };
    if let Some((head, tail)) = destination.rsplit_once(':') {
        if let Ok(last) = tail.parse::<u64>() {
            if last == 0 {
                return None;
            }
            target.line = Some(last);
            target.path = head.into();
            if let Some((path, line)) = head.rsplit_once(':') {
                if let Ok(line) = line.parse::<u64>() {
                    if line == 0 {
                        return None;
                    }
                    target.path = path.into();
                    target.line = Some(line);
                    target.column = Some(last);
                }
            }
        }
    }
    Some(target)
}

pub(crate) fn recover(
    session: &str,
    pane: &Value,
    cwd: Option<&Path>,
    candidates: &[Candidate],
) -> Result<Vec<Option<Target>>> {
    ensure!(
        (1..=16).contains(&candidates.len()),
        "Invalid recovery batch"
    );
    ensure!(
        candidates.iter().all(|c| !c.label.trim().is_empty()
            && c.label.len() <= 512
            && c.context.len() <= 1024
            && normalized(&c.context).contains(&normalized(&c.label))),
        "Invalid recovery candidate"
    );
    let program = pane["pane_command"]
        .as_str()
        .and_then(|command| command.split_whitespace().next())
        .context("Missing live Codex command")?;
    ensure!(
        Path::new(program)
            .file_name()
            .is_some_and(|name| name == "codex"),
        "The source pane is not running Codex"
    );
    let deadline = Instant::now() + Duration::from_secs(2);
    let identity = mapped_identity(
        &util::state("codex-zellij-titles")?,
        session,
        pane,
        deadline,
    )?;
    let home = std::env::var_os("CODEX_HOME")
        .map(PathBuf::from)
        .unwrap_or(util::home()?.join(".codex"));
    let path = transcript(&home.join("sessions"), &identity, deadline)?;
    let result = resolve_transcript(
        &path,
        &identity,
        cwd.context("Missing pane cwd")?,
        candidates,
        deadline,
    )?;
    ensure!(
        mapped_identity(
            &util::state("codex-zellij-titles")?,
            session,
            pane,
            deadline
        )? == identity,
        "Codex conversation changed during lookup"
    );
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn log(path: &Path, id: &str, cwd: &Path, markdown: &str) {
        let meta = json!({"type":"session_meta","payload":{"id":id,"cwd":cwd}});
        let message = json!({"type":"response_item","payload":{"type":"message","role":"assistant","content":[{"type":"output_text","text":markdown}]}});
        fs::write(path, format!("{meta}\n{message}\n")).unwrap();
    }
    #[test]
    fn resolves_context_and_rejects_conflicts_code_missing_and_wrong_transcripts() {
        let dir = tempfile::tempdir().unwrap();
        let image = dir.path().join("gift.png");
        let other = dir.path().join("other.png");
        fs::write(&image, "image").unwrap();
        fs::write(&other, "other").unwrap();
        let path = dir.path().join("log.jsonl");
        let candidate = |context: &str| Candidate {
            label: "gift comparison".into(),
            context: context.into(),
        };
        let markdown = format!("Open [gift comparison]({0}) now.\n\nOpen [gift comparison]({0}) now.\n\nOld [gift comparison]({1}) then.\n\n```md\nOpen [gift comparison]({1}) now.\n```\n\n`[gift comparison]({1})`",image.display(),other.display());
        log(&path, "thread", dir.path(), &markdown);
        let resolve = |candidates: &[Candidate]| {
            resolve_transcript(
                &path,
                "thread",
                dir.path(),
                candidates,
                Instant::now() + Duration::from_secs(1),
            )
            .unwrap()
        };
        let result = resolve(&[
            candidate("Open gift comparison now."),
            candidate("gift comparison"),
        ]);
        assert_eq!(result[0].as_ref().unwrap().path, image.to_str().unwrap());
        assert!(
            result[1].is_none(),
            "Conflicting destinations must not be guessed"
        );
        log(
            &path,
            "thread",
            dir.path(),
            &format!("Open [gift comparison]({}:42:7) now.", image.display()),
        );
        let positioned = resolve(&[candidate("Open gift comparison now.")]);
        let positioned = positioned[0].as_ref().unwrap();
        assert_eq!(
            (positioned.path.as_str(), positioned.line, positioned.column),
            (image.to_str().unwrap(), Some(42), Some(7))
        );
        fs::remove_file(&image).unwrap();
        assert!(resolve(&[candidate("Open gift comparison now.")])[0].is_none());
        assert!(resolve_transcript(
            &path,
            "another",
            dir.path(),
            &[],
            Instant::now() + Duration::from_secs(1)
        )
        .is_err());
        assert!(resolve_transcript(
            &path,
            "thread",
            &std::env::temp_dir(),
            &[],
            Instant::now() + Duration::from_secs(1)
        )
        .is_err());
    }
    #[test]
    fn mapping_never_uses_directory_as_conversation_identity() {
        let dir = tempfile::tempdir().unwrap();
        let pane = json!({"id":4,"title":"Codex ready"});
        let first = "019a1234-abcd-7000-aaaa-bbbbbbbbbbbb";
        let second = "019a1234-abcd-7000-aaaa-cccccccccccc";
        let record = json!({"session":"test","pane":4,"title":"Codex ready","ended":false});
        fs::write(dir.path().join(format!("{first}.json")), record.to_string()).unwrap();
        let resolve = || {
            mapped_identity(
                dir.path(),
                "test",
                &pane,
                Instant::now() + Duration::from_secs(1),
            )
        };
        assert_eq!(resolve().unwrap(), first);
        assert!(mapped_identity(
            dir.path(),
            "test",
            &json!({"id":4,"title":"different"}),
            Instant::now() + Duration::from_secs(1)
        )
        .is_err());
        fs::write(
            dir.path().join(format!("{second}.json")),
            record.to_string(),
        )
        .unwrap();
        assert!(resolve().is_err(), "Multiple owners must disable recovery");
    }
}

#[cfg(test)]
mod live_pane_tests {
    use super::*;
    #[test]
    fn a_stale_title_cannot_recover_after_codex_exits() {
        let pane = serde_json::json!({"id":4,"title":"Codex ready","pane_command":"/bin/zsh"});
        let error = recover(
            "test",
            &pane,
            Some(Path::new("/tmp")),
            &[Candidate {
                label: "gift comparison".into(),
                context: "gift comparison".into(),
            }],
        )
        .err()
        .unwrap();
        assert!(error.to_string().contains("not running Codex"), "{error:#}");
    }
}
