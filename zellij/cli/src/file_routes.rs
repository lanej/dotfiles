//! File dispatch stays on the source pane's host; filenames never become shell code.
use crate::util::*;
use anyhow::{bail, ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::HashSet;
use std::fs;
use std::io::{Read, Seek, SeekFrom};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub path: String,
    #[serde(default)]
    pub host: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub line: Option<u64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub column: Option<u64>,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Handler {
    Neovim,
    Image,
    Model,
    System,
    #[serde(rename = "system-or-neovim")]
    SystemOrNeovim,
    Command,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Launch {
    Pane,
    Background,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Route {
    extensions: Vec<String>,
    handler: Handler,
    command: Option<Vec<String>>,
    launch: Option<Launch>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Table {
    routes: Vec<Route>,
}

impl Table {
    fn parse(raw: &str) -> Result<Self> {
        let table: Self = toml::from_str(raw)?;
        let mut extensions = HashSet::new();
        for route in &table.routes {
            ensure!(!route.extensions.is_empty(), "A route needs extensions");
            for extension in &route.extensions {
                ensure!(
                    !extension.is_empty()
                        && !extension.starts_with('.')
                        && !extension.ends_with('.')
                        && extension
                            .chars()
                            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | '_')),
                    "Invalid extension: {extension}"
                );
                ensure!(
                    extensions.insert(extension.to_ascii_lowercase()),
                    "Duplicate extension: {extension}"
                );
            }
            if route.handler == Handler::Command {
                let command = route
                    .command
                    .as_ref()
                    .context("A command route needs a command array")?;
                ensure!(
                    !command.is_empty() && !command[0].is_empty(),
                    "A command route needs a program"
                );
                ensure!(
                    route.launch.is_some(),
                    "A command route needs launch = pane or background"
                );
                for argument in command {
                    let plain = argument
                        .replace("{path}", "")
                        .replace("{line}", "")
                        .replace("{column}", "");
                    ensure!(
                        !plain.contains(['{', '}']),
                        "Unknown placeholder in {argument}"
                    );
                    ensure!(!argument.contains('\0'), "Invalid command argument");
                }
                ensure!(
                    !command[0].contains(['{', '}']),
                    "The command program cannot be a placeholder"
                );
            } else {
                ensure!(
                    route.command.is_none() && route.launch.is_none(),
                    "Only command routes accept command and launch"
                );
            }
        }
        Ok(table)
    }

    fn load() -> Result<Self> {
        let path = std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
            .unwrap_or(home()?.join(".config"))
            .join("zellij/file-routes.toml");
        let raw = match fs::read_to_string(&path) {
            Ok(raw) => raw,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
                include_str!("../../file-routes.toml").into()
            }
            Err(error) => return Err(error).with_context(|| path.display().to_string()),
        };
        Self::parse(&raw).with_context(|| format!("Invalid routing table {}", path.display()))
    }

    fn route(&self, path: &Path) -> Option<&Route> {
        let name = path.file_name()?.to_str()?.to_ascii_lowercase();
        self.routes
            .iter()
            .flat_map(|route| {
                let name = &name;
                route.extensions.iter().filter_map(move |ext| {
                    name.ends_with(&format!(".{}", ext.to_ascii_lowercase()))
                        .then_some((ext.len(), route))
                })
            })
            .max_by_key(|(length, _)| *length)
            .map(|(_, route)| route)
    }
}

pub fn preview(path: &Path) -> Result<crate::image_hints::Preview> {
    let model = Table::load()?
        .route(path)
        .is_some_and(|route| route.handler == Handler::Model);
    crate::image_hints::Preview::new(path, model)
}

pub fn resolve(target: &Target, cwd: Option<&Path>) -> Result<PathBuf> {
    ensure!(
        !target.path.chars().any(char::is_control),
        "Invalid filename"
    );
    ensure!(
        target.line != Some(0) && target.column != Some(0),
        "File positions start at 1"
    );
    if !target.host.is_empty() && !target.host.eq_ignore_ascii_case("localhost") {
        let hostname = run("hostname", &[], Instant::now() + Duration::from_secs(2))?;
        let hostname = hostname.trim();
        ensure!(
            hostname.eq_ignore_ascii_case(&target.host)
                || hostname
                    .split('.')
                    .next()
                    .is_some_and(|short| short.eq_ignore_ascii_case(&target.host)),
            "The file link belongs to a different host: {}",
            target.host
        );
    }
    let path = Path::new(&target.path);
    let path = match target.path.strip_prefix("~/") {
        Some(rest) => home()?.join(rest),
        None if path.is_absolute() => path.to_owned(),
        None => cwd
            .context("The Codex working directory could not be established")?
            .join(path),
    };
    ensure!(
        path.is_file(),
        "File does not exist in this worktree: {}",
        path.display()
    );
    Ok(path.canonicalize()?)
}

fn mime_handler(mime: &str) -> Handler {
    match mime.trim() {
        "text/html" | "application/xhtml+xml" => Handler::SystemOrNeovim,
        mime if mime.starts_with("text/")
            || matches!(
                mime,
                "application/json" | "application/xml" | "application/javascript" | "inode/x-empty"
            ) =>
        {
            Handler::Neovim
        }
        "image/png" | "image/jpeg" | "image/webp" | "image/gif" | "image/bmp" | "image/tiff"
        | "image/avif" | "image/svg+xml" | "image/x-icon" | "image/heic" | "image/jxl" => {
            Handler::Image
        }
        _ => Handler::System,
    }
}

fn arguments(template: &[String], target: &Target) -> Vec<String> {
    template
        .iter()
        .map(|arg| {
            // Expand template tokens once; a filename containing another token is literal.
            let mut expanded = String::new();
            let mut rest = arg.as_str();
            while let Some(start) = rest.find('{') {
                expanded.push_str(&rest[..start]);
                let end = rest[start..].find('}').unwrap() + start;
                match &rest[start..=end] {
                    "{path}" => expanded.push_str(&target.path),
                    "{line}" => expanded.push_str(&target.line.unwrap_or(1).to_string()),
                    "{column}" => expanded.push_str(&target.column.unwrap_or(1).to_string()),
                    _ => unreachable!("validated routing table"),
                }
                rest = &rest[end + 1..];
            }
            expanded.push_str(rest);
            expanded
        })
        .collect()
}

/// Background launch success means the program started, not that a GUI displayed the file.
fn background(args: &[String], cwd: &Path) -> Result<()> {
    let mut error = tempfile::tempfile()?;
    let mut child = Command::new(&args[0])
        .args(&args[1..])
        .current_dir(cwd)
        .process_group(0)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(error.try_clone()?)
        .spawn()
        .with_context(|| format!("Could not start {}", args[0]))?;
    let deadline = Instant::now() + Duration::from_millis(250);
    loop {
        if let Some(status) = child.try_wait()? {
            if !status.success() {
                error.seek(SeekFrom::Start(0))?;
                let mut message = String::new();
                error.take(16 * 1024).read_to_string(&mut message)?;
                bail!("{} exited with {status}: {}", args[0], message.trim());
            }
            return Ok(());
        }
        if Instant::now() >= deadline {
            // Do not kill an associated application just because it stays open.
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

fn system_open(path: &str, cwd: &Path) -> Result<()> {
    let program = if cfg!(target_os = "macos") {
        "open"
    } else {
        "xdg-open"
    };
    background(&[program.into(), path.into()], cwd)
}

fn graphical_session_possible() -> bool {
    // macOS LaunchServices can open apps from a remote shell. On Linux,
    // avoid xdg-open's terminal-browser fallback when no display is available.
    cfg!(target_os = "macos")
        || ["DISPLAY", "WAYLAND_DISPLAY"]
            .iter()
            .any(|name| std::env::var_os(name).is_some_and(|value| !value.is_empty()))
}

pub fn new_pane(
    session: &str,
    origin: u64,
    pane: &Value,
    cwd: &Path,
    args: &[String],
    name: &str,
) -> Result<()> {
    let id = create_pane(session, origin, pane, cwd, args, name)?;
    focus_pane(session, &id)
}

fn create_pane(
    session: &str,
    origin: u64,
    pane: &Value,
    cwd: &Path,
    args: &[String],
    name: &str,
) -> Result<String> {
    let current = source_pane(session, origin, pane)?;
    let target = target_session(session)?;
    let mut client = target.client()?;
    client.terminal_id = Some(origin.try_into()?);
    let floating = flag(&current, "is_floating");
    if !floating {
        client.floating(number(pane, "tab_id")?.try_into()?, false)?;
    }
    let result = client
        .new_pane(
            crate::ipc::contract::RunCommandAction {
                command: "zellij-helper".into(),
                args: std::iter::once("file-run".to_owned())
                    .chain(args.iter().cloned())
                    .collect(),
                cwd: Some(
                    cwd.to_str()
                        .context("Expected UTF-8 working directory")?
                        .into(),
                ),
                ..Default::default()
            },
            clean(name, 120),
            crate::ipc::Placement {
                floating,
                near_current_pane: true,
                direction: (!floating).then_some(crate::ipc::contract::Direction::Right),
                ..Default::default()
            },
        )
        .context("Could not open file pane")?;
    let id = result.trim();
    Ok(id.to_owned())
}

pub fn focus_pane(session: &str, id: &str) -> Result<()> {
    let result = target_session(session)?
        .client()?
        .focus(id.strip_prefix("terminal_").unwrap_or(id).parse()?);
    if result.is_err() {
        // Closing/hiding the receiver can already have restored this pane's focus.
        let number: u64 = id.strip_prefix("terminal_").unwrap_or(id).parse()?;
        if snapshot(session, "panes")?.iter().any(|pane| {
            pane["id"].as_u64() == Some(number)
                && !flag(pane, "is_plugin")
                && flag(pane, "is_focused")
        }) {
            return Ok(());
        }
    }
    result.map(|_| ())
}

fn codex_directory_argument(pane: &Value) -> Option<&str> {
    let (program, args) = pane["pane_command"].as_str()?.split_once(' ')?;
    if Path::new(program).file_name()?.to_str()? != "codex" {
        return None;
    }
    args.strip_prefix("--cd ")
        .or_else(|| args.strip_prefix("--cd="))
        .or_else(|| args.strip_prefix("-C ").or_else(|| args.strip_prefix("-C")))
}

fn registered_codex_directory(cwd: &str, argument: &str) -> Option<PathBuf> {
    let worktrees = run(
        "git",
        &["-C", cwd, "worktree", "list", "--porcelain", "-z"],
        Instant::now() + Duration::from_secs(1),
    )
    .ok()?;
    let linked: Vec<_> = worktrees
        .split('\0')
        .filter_map(|record| record.strip_prefix("worktree "))
        .skip(1)
        .map(Path::new)
        .collect();
    let mut matches = argument
        .match_indices(' ')
        .map(|(index, _)| Path::new(&argument[..index]))
        .filter_map(|candidate| {
            let root = linked.iter().find(|root| candidate.starts_with(root))?;
            let directory = candidate.canonicalize().ok()?;
            let root = root.canonicalize().ok()?;
            (directory.starts_with(root) && directory.is_dir()).then_some(directory)
        });
    let directory = matches.next()?;
    if matches.next().is_some() {
        return None;
    }
    Some(directory)
}

pub(crate) fn source_directory(pane: &Value) -> Result<Option<PathBuf>> {
    let pane_cwd = text(pane, "pane_cwd")?;
    let cwd = Path::new(pane_cwd);
    ensure!(
        cwd.is_absolute(),
        "The source pane has no absolute working directory"
    );
    let Some(argument) = codex_directory_argument(pane) else {
        return Ok(Some(cwd.to_owned()));
    };
    // Zellij flattens argv. A following option can delimit the --cd directory.
    // A startup prompt has no option delimiter, so check Git's registered roots.
    let mut directories = argument
        .match_indices(' ')
        .filter_map(|(index, _)| {
            let option = argument[index + 1..].split([' ', '=']).next()?;
            let is_option = if let Some(long) = option.strip_prefix("--") {
                long.starts_with(|ch: char| ch.is_ascii_alphabetic())
                    && long
                        .chars()
                        .all(|ch| ch.is_ascii_alphanumeric() || ch == '-')
            } else {
                option.len() == 2
                    && option.starts_with('-')
                    && option.as_bytes()[1].is_ascii_alphabetic()
            };
            is_option.then_some(&argument[..index])
        })
        .chain(std::iter::once(argument))
        .filter(|candidate| !candidate.is_empty())
        .map(|candidate| cwd.join(candidate))
        .filter(|path| path.is_dir());
    let directory = directories.next();
    if directories.next().is_some() {
        return Ok(None);
    }
    Ok(directory.or_else(|| registered_codex_directory(pane_cwd, argument)))
}

pub(crate) fn source_pane(session: &str, origin: u64, expected: &Value) -> Result<Value> {
    let panes = snapshot(session, "panes")?;
    let current = panes
        .iter()
        .find(|p| p["id"].as_u64() == Some(origin) && !flag(p, "is_plugin") && !flag(p, "exited"))
        .context("The source pane closed")?;
    ensure!(
        current["tab_id"] == expected["tab_id"]
            && current["pane_cwd"] == expected["pane_cwd"]
            && current["terminal_command"] == expected["terminal_command"]
            && codex_directory_argument(current) == codex_directory_argument(expected),
        "The source pane moved or changed; select the file again"
    );
    Ok(current.clone())
}

pub fn run_program(args: &[String]) -> Result<()> {
    ensure!(!args.is_empty(), "Missing program");
    let status = Command::new(&args[0]).args(&args[1..]).status()?;
    ensure!(status.success(), "{} exited with {status}", args[0]);
    Ok(())
}

pub fn open(
    session: &str,
    origin: u64,
    pane: &Value,
    cwd: Option<&Path>,
    target: Target,
) -> Result<()> {
    let server = crate::context::Session::resolve(session)?;
    let path = resolve(&target, cwd)?;
    let cwd = cwd.unwrap_or(Path::new(text(pane, "pane_cwd")?));
    let table = Table::load()?;
    let route = table.route(&path);
    let handler = match route {
        Some(route) => route.handler,
        None => mime_handler(&run(
            "file",
            &[
                "--brief",
                "--mime-type",
                "--",
                path.to_str().context("Filename is not UTF-8")?,
            ],
            Instant::now() + Duration::from_secs(3),
        )?),
    };
    let target = Target {
        path: path.to_str().context("Filename is not UTF-8")?.into(),
        ..target
    };
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .context("Missing filename")?;
    server.validate(session)?;
    source_pane(session, origin, pane)?;
    match handler {
        Handler::Neovim => crate::editor::open(session, origin, pane, cwd, &target),
        Handler::Image | Handler::Model => {
            let preview = crate::image_hints::Preview::new(&path, handler == Handler::Model)?;
            let id = crate::image_hints::show(&server, number(pane, "tab_id")?, preview, |slot| {
                create_pane(
                    session,
                    origin,
                    pane,
                    cwd,
                    &[
                        "zellij-helper".into(),
                        "image-view".into(),
                        "--slot".into(),
                        slot.into(),
                    ],
                    "Preview",
                )
            })?;
            focus_pane(session, &id)
        }
        Handler::System => system_open(&target.path, cwd).with_context(|| {
            format!(
                "Could not open {} on this host; the file has not been transferred",
                target.path
            )
        }),
        Handler::SystemOrNeovim => {
            if graphical_session_possible() && system_open(&target.path, cwd).is_ok() {
                return Ok(());
            }
            crate::editor::open(session, origin, pane, cwd, &target)
        }
        Handler::Command => {
            let route = route.unwrap();
            let args = arguments(route.command.as_ref().unwrap(), &target);
            match route.launch.unwrap() {
                Launch::Pane => new_pane(session, origin, pane, cwd, &args, name),
                Launch::Background => background(&args, cwd),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn routes_and_literal_argument_expansion() {
        let table = Table::parse(
            r#"
[[routes]]
extensions = ["gz"]
handler = "system"
[[routes]]
extensions = ["tar.gz"]
handler = "command"
command = ["viewer", "{path}", "{line}:{column}"]
launch = "pane"
"#,
        )
        .unwrap();
        let route = table.route(Path::new("archive.TAR.GZ")).unwrap();
        assert_eq!(route.handler, Handler::Command);
        let target = Target {
            path: "/tmp/a {line};$(x).tar.gz".into(),
            line: Some(42),
            ..Default::default()
        };
        assert_eq!(
            arguments(route.command.as_ref().unwrap(), &target),
            ["viewer", "/tmp/a {line};$(x).tar.gz", "42:1"]
        );
        assert!(Table::parse("[[routes]]\nextensions=['rs','RS']\nhandler='neovim'").is_err());
        assert!(Table::parse("[[routes]]\nextensions=['x']\nhandler='command'\ncommand=['app','{unknown}']\nlaunch='pane'").is_err());
        assert_eq!(mime_handler("text/plain\n"), Handler::Neovim);
        assert_eq!(mime_handler("text/html"), Handler::SystemOrNeovim);
        assert_eq!(
            mime_handler("application/xhtml+xml"),
            Handler::SystemOrNeovim
        );
        assert_eq!(mime_handler("application/pdf"), Handler::System);
    }

    #[test]
    fn shipped_table_and_resolution() {
        let table = Table::parse(include_str!("../../file-routes.toml")).unwrap();
        assert_eq!(
            table.route(Path::new("file.SVG")).unwrap().handler,
            Handler::Image
        );
        for name in ["item.GLB", "item.gltf", "box.stl", "box.obj", "scan.ply"] {
            assert_eq!(
                table.route(Path::new(name)).unwrap().handler,
                Handler::Model,
                "{name}"
            );
        }
        for name in ["report.html", "report.HTM", "report.xhtml"] {
            assert_eq!(
                table.route(Path::new(name)).unwrap().handler,
                Handler::SystemOrNeovim,
                "{name}"
            );
        }
        let work = tempfile::tempdir().unwrap();
        fs::write(work.path().join("hello world"), "text").unwrap();
        let target = Target {
            path: "hello world".into(),
            ..Default::default()
        };
        assert_eq!(
            resolve(&target, Some(work.path())).unwrap(),
            work.path().canonicalize().unwrap().join("hello world")
        );
        assert!(resolve(
            &Target {
                path: "missing".into(),
                ..target
            },
            Some(work.path())
        )
        .is_err());
    }

    #[test]
    fn unavailable_codex_directory_does_not_fall_back_for_relative_paths() {
        let work = tempfile::tempdir().unwrap();
        let prefix = work.path().join("project");
        fs::create_dir(&prefix).unwrap();
        let existing = prefix.join("report.html");
        fs::write(&existing, "text").unwrap();
        let pane = serde_json::json!({
            "pane_cwd": prefix,
            "pane_command": format!("codex --cd {} archive/worktree --no-alt-screen", prefix.display()),
        });
        let cwd = source_directory(&pane).unwrap();
        assert_eq!(cwd, None);
        let relative = Target {
            path: "report.html".into(),
            ..Default::default()
        };
        assert!(resolve(&relative, cwd.as_deref()).is_err());
        let absolute = Target {
            path: existing.display().to_string(),
            ..Default::default()
        };
        assert_eq!(
            resolve(&absolute, cwd.as_deref()).unwrap(),
            existing.canonicalize().unwrap()
        );
    }
}
