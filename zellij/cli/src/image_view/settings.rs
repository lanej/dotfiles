use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use std::collections::BTreeMap;
use std::fs;
use std::path::PathBuf;

const REGISTRY: &str = include_str!("../../../../config/keybindings.toml");
const ROUTES: &str = include_str!("../../../file-routes.toml");

#[derive(Deserialize)]
struct Registry {
    image_view: Option<BTreeMap<Action, Vec<String>>>,
}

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
    #[serde(skip)]
    keys: BTreeMap<Action, Vec<String>>,
    pub programs: Programs,
    macos: Desktop,
    linux: Desktop,
    #[serde(skip)]
    bindings: BTreeMap<u8, Action>,
}

#[cfg(test)]
impl Default for Settings {
    fn default() -> Self {
        Self::parse(REGISTRY, toml::Table::new()).expect("valid bundled image viewer settings")
    }
}

impl Settings {
    pub fn load() -> Result<Self> {
        let path = std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
            .unwrap_or(crate::util::home()?.join(".config"))
            .join("dotfiles/keybindings.toml");
        let raw = match fs::read_to_string(&path) {
            Ok(raw) => raw,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => REGISTRY.into(),
            Err(e) => return Err(e).with_context(|| path.display().to_string()),
        };
        let programs = crate::file_routes::image_settings()?;
        Self::parse(&raw, programs).context("Invalid image_view keys or programs")
    }

    fn parse(registry: &str, programs: toml::Table) -> Result<Self> {
        let mut defaults: toml::Table = toml::from_str(ROUTES)?;
        let mut defaults = defaults.remove("image_view").context("Missing defaults")?;
        for (section, values) in programs {
            let table = defaults
                .get_mut(section.as_str())
                .and_then(toml::Value::as_table_mut)
                .with_context(|| format!("Unknown image viewer section {section}"))?;
            let overrides = values.as_table().context("Expected a settings table")?;
            table.extend(overrides.clone());
        }
        let mut settings: Self = defaults.try_into()?;
        settings.keys = match toml::from_str::<Registry>(registry)?.image_view {
            Some(keys) => keys,
            None => toml::from_str::<Registry>(REGISTRY)?
                .image_view
                .context("Missing image viewer bindings")?,
        };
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
    fn registry_keys_replace_aliases_and_update_controls() {
        let registry = "[image_view]\ncopy_path=['y']\nzoom_in=['z']\nzoom_out=['-']\nclose=['q']";
        let settings = Settings::parse(registry, toml::Table::new()).unwrap();
        assert_eq!(settings.action(b'y'), Some(Action::CopyPath));
        assert_eq!(settings.action(b'o'), None);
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
        for keys in [
            "close=['o']\nopen_file=['o']",
            "close=[]",
            "close=['bad']",
            "close=['q']\ntypo=['x']",
        ] {
            let raw = format!("[image_view]\n{keys}");
            assert!(Settings::parse(&raw, toml::Table::new()).is_err(), "{raw}");
        }
        for raw in [
            "[linux]\ncopy=[]",
            "[macos]\nopen_file=['']",
            "[programs]\nunknown='test'",
        ] {
            let programs = toml::from_str(raw).unwrap();
            assert!(Settings::parse(REGISTRY, programs).is_err(), "{raw}");
        }
    }
}
