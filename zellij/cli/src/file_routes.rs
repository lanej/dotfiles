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

#[derive(Clone, Copy, Debug, PartialEq)]
enum Handler {
    Neovim,
    Image,
    Model,
    Default,
    Application,
}

impl Handler {
    fn parse(value: &str) -> Result<Self> {
        match value {
            "neovim" => Ok(Self::Neovim),
            "image" => Ok(Self::Image),
            "model" => Ok(Self::Model),
            "default" | "system" => Ok(Self::Default),
            "application" | "command" => Ok(Self::Application),
            _ => bail!("Unknown file handler: {value}"),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Dispatch {
    primary: Handler,
    fallback: Option<Handler>,
}

impl Dispatch {
    fn direct(primary: Handler) -> Self {
        Self {
            primary,
            fallback: None,
        }
    }

    fn run(self, mut attempt: impl FnMut(Handler) -> Result<()>) -> Result<()> {
        match (attempt(self.primary), self.fallback) {
            (Err(error), Some(fallback)) => {
                let message = || format!("Preferred {:?} failed: {error:#}", self.primary);
                attempt(fallback).with_context(message)
            }
            (result, _) => result,
        }
    }
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq)]
#[serde(rename_all = "lowercase")]
enum Launch {
    Pane,
    Background,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RouteConfig {
    extensions: Vec<String>,
    handler: String,
    fallback: Option<String>,
    command: Option<Vec<String>>,
    launch: Option<Launch>,
}

#[derive(Debug, Deserialize)]
#[serde(try_from = "RouteConfig")]
struct Route {
    extensions: Vec<String>,
    plan: Dispatch,
    command: Option<Vec<String>>,
    launch: Option<Launch>,
}

impl TryFrom<RouteConfig> for Route {
    type Error = anyhow::Error;

    fn try_from(config: RouteConfig) -> Result<Self> {
        let plan = if config.handler == "system-or-neovim" {
            ensure!(
                config.fallback.is_none(),
                "Legacy system-or-neovim already specifies a fallback"
            );
            Dispatch {
                primary: Handler::Default,
                fallback: Some(Handler::Neovim),
            }
        } else {
            Dispatch {
                primary: Handler::parse(&config.handler)?,
                fallback: config.fallback.as_deref().map(Handler::parse).transpose()?,
            }
        };
        Ok(Self {
            extensions: config.extensions,
            plan,
            command: config.command,
            launch: config.launch,
        })
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Table {
    routes: Vec<Route>,
    #[serde(default)]
    image_view: toml::Table,
}

pub(crate) fn image_settings() -> Result<toml::Table> {
    Ok(Table::load()?.image_view)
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
            if let Some(fallback) = route.plan.fallback {
                ensure!(
                    fallback != route.plan.primary,
                    "Fallback must differ from handler"
                );
                ensure!(
                    fallback != Handler::Application,
                    "Fallback cannot be a specific application"
                );
                ensure!(
                    route.plan.primary == Handler::Default
                        || (route.plan.primary == Handler::Application
                            && route.launch.unwrap_or(Launch::Background) == Launch::Background),
                    "Fallback requires a default or background application handler"
                );
            }
            if route.plan.primary == Handler::Application {
                let command = route
                    .command
                    .as_ref()
                    .context("An application route needs a command array")?;
                ensure!(
                    !command.is_empty() && !command[0].is_empty(),
                    "An application route needs a program"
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
                    "Only application routes accept command and launch"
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
        .is_some_and(|route| route.plan.primary == Handler::Model);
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

fn mime_handler(mime: &str) -> Dispatch {
    match mime.trim() {
        "text/html" | "application/xhtml+xml" => Dispatch {
            primary: Handler::Default,
            fallback: Some(Handler::Neovim),
        },
        mime if mime.starts_with("text/")
            || matches!(
                mime,
                "application/json" | "application/xml" | "application/javascript" | "inode/x-empty"
            ) =>
        {
            Dispatch::direct(Handler::Neovim)
        }
        "image/png" | "image/jpeg" | "image/webp" | "image/gif" | "image/bmp" | "image/tiff"
        | "image/avif" | "image/svg+xml" | "image/x-icon" | "image/heic" | "image/jxl" => {
            Dispatch::direct(Handler::Image)
        }
        _ => Dispatch::direct(Handler::Default),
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
pub(crate) fn background(args: &[String], cwd: &Path) -> Result<()> {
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
    let plan = match route {
        Some(route) => route.plan,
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
    plan.run(|handler| {
        if handler != plan.primary {
            server.validate(session)?;
            source_pane(session, origin, pane)?;
        }
        match handler {
            Handler::Neovim => crate::editor::open(session, origin, pane, cwd, &target),
            Handler::Image | Handler::Model => {
                let preview = crate::image_hints::Preview::new(&path, handler == Handler::Model)?;
                let tab_id = number(pane, "tab_id")?;
                let id = crate::image_hints::show(&server, tab_id, preview, |slot| {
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
            Handler::Default => {
                if handler == plan.primary && plan.fallback.is_some() {
                    ensure!(
                        graphical_session_possible(),
                        "No graphical session available for the default application"
                    );
                }
                system_open(&target.path, cwd).with_context(|| {
                    format!(
                        "Could not open {} on this host; the file has not been transferred",
                        target.path
                    )
                })
            }
            Handler::Application => {
                let route = route.unwrap();
                let args = arguments(route.command.as_ref().unwrap(), &target);
                match route.launch.unwrap_or(Launch::Background) {
                    Launch::Pane => new_pane(session, origin, pane, cwd, &args, name),
                    Launch::Background => background(&args, cwd),
                }
            }
        }
    })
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
        assert_eq!(route.plan.primary, Handler::Application);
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
        assert_eq!(
            mime_handler("text/plain\n"),
            Dispatch::direct(Handler::Neovim)
        );
        for mime in ["text/html", "application/xhtml+xml"] {
            assert_eq!(
                mime_handler(mime),
                Dispatch {
                    primary: Handler::Default,
                    fallback: Some(Handler::Neovim),
                }
            );
        }
        assert_eq!(
            mime_handler("application/pdf"),
            Dispatch::direct(Handler::Default)
        );
    }

    #[test]
    fn routing_policy_and_legacy_aliases() {
        let table = Table::parse(
            r#"
[[routes]]
extensions = ["html"]
handler = "system-or-neovim"
[[routes]]
extensions = ["pdf"]
handler = "system"
[[routes]]
extensions = ["old"]
handler = "command"
command = ["viewer", "{path}"]
launch = "pane"
[[routes]]
extensions = ["new"]
handler = "application"
command = ["viewer", "{path}"]
fallback = "default"
"#,
        )
        .unwrap();
        assert_eq!(table.routes[0].plan, mime_handler("text/html"));
        assert_eq!(table.routes[1].plan, Dispatch::direct(Handler::Default));
        assert_eq!(table.routes[2].plan, Dispatch::direct(Handler::Application));
        assert_eq!(table.routes[2].launch, Some(Launch::Pane));
        assert_eq!(
            table.routes[3].plan,
            Dispatch {
                primary: Handler::Application,
                fallback: Some(Handler::Default),
            }
        );
        assert_eq!(
            table.routes[3].launch.unwrap_or(Launch::Background),
            Launch::Background
        );

        for config in [
            "handler='default'\nfallback='default'",
            "handler='default'\nfallback='application'",
            "handler='system-or-neovim'\nfallback='neovim'",
            "handler='application'\ncommand=['app']\nlaunch='pane'\nfallback='neovim'",
            "handler='neovim'\nfallback='default'",
            "handler='unknown'",
            "handler='default'\nfallback='unknown'",
            "handler='application'",
            "handler='default'\ncommand=['app']",
        ] {
            let raw = format!("[[routes]]\nextensions=['x']\n{config}");
            assert!(Table::parse(&raw).is_err(), "{config}");
        }
    }

    #[test]
    fn dispatch_only_falls_back_on_failure() {
        let plan = mime_handler("text/html");
        let mut attempts = Vec::new();
        plan.run(|handler| {
            attempts.push(handler);
            Ok(())
        })
        .unwrap();
        assert_eq!(attempts, [Handler::Default]);

        attempts.clear();
        plan.run(|handler| {
            attempts.push(handler);
            ensure!(handler != Handler::Default, "opener failed");
            Ok(())
        })
        .unwrap();
        assert_eq!(attempts, [Handler::Default, Handler::Neovim]);

        let error = plan.run(|handler| bail!("failed {handler:?}")).unwrap_err();
        let message = format!("{error:#}");
        assert!(message.contains("failed Default"));
        assert!(message.contains("failed Neovim"));

        attempts.clear();
        assert!(Dispatch::direct(Handler::Default)
            .run(|handler| {
                attempts.push(handler);
                bail!("opener failed")
            })
            .is_err());
        assert_eq!(attempts, [Handler::Default]);
    }

    #[test]
    fn shipped_table_and_resolution() {
        let table = Table::parse(include_str!("../../file-routes.toml")).unwrap();
        assert_eq!(
            table.route(Path::new("file.SVG")).unwrap().plan.primary,
            Handler::Image
        );
        for name in ["item.GLB", "item.gltf", "box.stl", "box.obj", "scan.ply"] {
            assert_eq!(
                table.route(Path::new(name)).unwrap().plan.primary,
                Handler::Model,
                "{name}"
            );
        }
        for name in ["report.html", "report.HTM", "report.xhtml"] {
            assert_eq!(
                table.route(Path::new(name)).unwrap().plan,
                Dispatch {
                    primary: Handler::Default,
                    fallback: Some(Handler::Neovim),
                },
                "{name}"
            );
        }
        assert_eq!(
            table.route(Path::new("file.pdf")).unwrap().plan,
            Dispatch::direct(Handler::Default)
        );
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
