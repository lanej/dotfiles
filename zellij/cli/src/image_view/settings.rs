use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;

const DEFAULTS: &str = include_str!("../../../image-view.toml");

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd)]
#[serde(rename_all = "snake_case")]
pub enum Action {
    CopyPath,
    OpenFolder,
    OpenFile,
    ZoomIn,
    ZoomOut,
    Fit,
    Actual,
    Reset,
    Left,
    Down,
    Up,
    Right,
    Close,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Programs {
    pub kitten: String,
    pub kitty: String,
    pub identify: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Desktop {
    copy: Vec<String>,
    wayland_copy: Option<Vec<String>>,
    pub open_folder: Vec<String>,
    pub open_file: Vec<String>,
}

impl Desktop {
    pub fn clipboard(&self) -> &[String] {
        if std::env::var_os("WAYLAND_DISPLAY").is_some() {
            if let Some(args) = &self.wayland_copy {
                if crate::util::exists(&args[0]) {
                    return args;
                }
            }
        }
        &self.copy
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Settings {
    keys: BTreeMap<Action, Vec<String>>,
    pub programs: Programs,
    macos: Desktop,
    linux: Desktop,
    #[serde(skip)]
    bindings: BTreeMap<u8, Action>,
}

impl Default for Settings {
    fn default() -> Self {
        Self::parse("").expect("valid bundled image viewer settings")
    }
}

impl Settings {
    pub fn load() -> Result<Self> {
        let path = std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
            .unwrap_or(crate::util::home()?.join(".config"))
            .join("zellij/image-view.toml");
        match fs::read_to_string(&path) {
            Ok(raw) => Self::parse(&raw).with_context(|| format!("Invalid {}", path.display())),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(Self::default()),
            Err(e) => Err(e).with_context(|| path.display().to_string()),
        }
    }

    fn parse(raw: &str) -> Result<Self> {
        let mut defaults: toml::Table = toml::from_str(DEFAULTS)?;
        for (section, values) in toml::from_str::<toml::Table>(raw)? {
            let table = defaults
                .get_mut(&section)
                .and_then(toml::Value::as_table_mut)
                .with_context(|| format!("Unknown image viewer section {section}"))?;
            let overrides = values.as_table().context("Expected a settings table")?;
            table.extend(overrides.clone());
        }
        let mut settings: Self = toml::Value::Table(defaults).try_into()?;
        for (action, keys) in &settings.keys {
            for key in keys {
                let bytes: &[u8] = match key.as_str() {
                    "Esc" => b"\x1b",
                    "Enter" => b"\r\n",
                    "Ctrl+C" => b"\x03",
                    _ if key.len() == 1 && key.as_bytes()[0].is_ascii_graphic() => key.as_bytes(),
                    _ => anyhow::bail!("Invalid image key {key:?}"),
                };
                for &byte in bytes {
                    ensure!(
                        settings.bindings.insert(byte, *action).is_none(),
                        "Duplicate image key {key:?}"
                    );
                }
            }
        }
        ensure!(
            settings.bindings.values().any(|a| *a == Action::Close),
            "Missing close key"
        );
        for name in [&settings.programs.kitten, &settings.programs.kitty] {
            ensure!(!name.trim().is_empty(), "Empty viewer executable");
        }
        check_command(&settings.programs.identify)?;
        for desktop in [&settings.linux, &settings.macos] {
            check_command(&desktop.copy)?;
            check_command(&desktop.open_file)?;
            check_command(&desktop.open_folder)?;
            if let Some(args) = &desktop.wayland_copy {
                check_command(args)?;
            }
        }
        Ok(settings)
    }

    pub fn desktop(&self) -> &Desktop {
        if cfg!(target_os = "macos") {
            &self.macos
        } else {
            &self.linux
        }
    }

    pub fn action(&self, key: u8) -> Option<Action> {
        self.bindings.get(&key).copied()
    }

    pub fn controls(&self, cols: u16, fit_only: bool) -> String {
        use Action::*;
        let first = |a| {
            self.keys
                .get(&a)
                .and_then(|keys| keys.first())
                .map_or("", String::as_str)
        };
        let mut labels = Vec::new();
        let mut add = |keys: &str, name: &str| {
            if !keys.is_empty() {
                labels.push(format!("{keys} {name}"));
            }
        };
        add(first(CopyPath), "copy");
        add(first(OpenFolder), "folder");
        add(first(OpenFile), "file");
        add(first(Close), "close");
        if !fit_only {
            let zoom = match (first(ZoomIn), first(ZoomOut)) {
                ("", out) => out.into(),
                (inc, "") => inc.into(),
                (inc, out) => format!("{inc}/{out}"),
            };
            add(&zoom, "zoom");
        }
        add(first(Fit), "fit");
        add(first(Reset), "reset");
        if !fit_only {
            add(first(Actual), "actual");
            let pan = [Left, Down, Up, Right].map(first);
            if pan.iter().all(|key| key.len() == 1) {
                add(&pan.concat(), "pan");
            }
        }
        let mut line = String::new();
        for label in labels {
            let gap = if line.is_empty() { "" } else { " " };
            if line.len() + label.len() + gap.len() <= usize::from(cols) {
                line.push_str(gap);
                line.push_str(&label);
            }
        }
        line
    }
}

fn check_command(args: &[String]) -> Result<()> {
    ensure!(
        args.first().is_some_and(|name| !name.trim().is_empty()),
        "Expected a command with a nonempty executable"
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn partial_settings_replace_aliases_and_update_controls() {
        let settings = Settings::parse("[keys]\ncopy_path=['y']\nzoom_in=['z']\nfit=[]").unwrap();
        assert_eq!(settings.action(b'y'), Some(Action::CopyPath));
        assert_eq!(settings.action(b'o'), Some(Action::OpenFolder));
        for byte in b"c+=f" {
            assert_eq!(settings.action(*byte), None);
        }
        let controls = settings.controls(80, false);
        assert!(controls.contains("y copy"));
        assert!(controls.contains("z/- zoom"));
        assert!(!controls.contains("fit"));
        assert!(!settings.controls(80, true).contains("zoom"));
    }

    #[test]
    fn invalid_settings_are_rejected() {
        for raw in [
            "[keys]\nopen_file=['o']",
            "[keys]\nclose=[]",
            "[keys]\nfit=['bad']",
            "[keys]\ntypo=['x']",
            "[linux]\ncopy=[]",
            "[macos]\nopen_file=['']",
            "[programs]\nunknown='test'",
        ] {
            assert!(Settings::parse(raw).is_err(), "{raw}");
        }
    }
}
