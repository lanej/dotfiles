use anyhow::{Context, Result};
use serde_json::Value;
use skim::prelude::{Skim, SkimItem, SkimOptionsBuilder};
use std::{env, fs, path::PathBuf};

fn theme() -> Result<String> {
    let directory = match env::var_os("DOTFILES_THEME_DIR") {
        Some(directory) => PathBuf::from(directory),
        None => crate::util::root()?.join("design-system/generated"),
    };
    let palette: Value = serde_json::from_slice(
        &fs::read(directory.join("colors.json"))
            .context("Cannot read picker theme; run make theme-generate")?,
    )?;
    let mapping = [
        ("normal", "text"),
        ("normal_bg", "surface"),
        ("current", "selection.fg"),
        ("current_bg", "selection.bg"),
        ("matched", "match"),
        ("matched_bg", "surface"),
        ("current_match", "match"),
        ("current_match_bg", "selection.bg"),
        ("query", "text"),
        ("query_bg", "surface"),
        ("cursor", "accent"),
        ("cursor_bg", "selection.bg"),
        ("selected", "status.success"),
        ("header", "heading"),
        ("prompt", "prompt"),
        ("info", "text.muted"),
        ("border", "border"),
        ("separator", "border"),
        ("spinner", "status.info"),
    ];
    let mut colors = vec!["dark".to_owned()];
    for (key, role) in mapping {
        let value = palette["roles"][role]
            .as_str()
            .with_context(|| format!("Missing picker theme role {role}"))?;
        let weight = if matches!(key, "query" | "current" | "current_match") {
            ":bold"
        } else {
            ""
        };
        colors.push(format!("{key}:{value}{weight}"));
    }
    Ok(colors.join(","))
}

/// Embed the selector and preserve the caller's typed identity. The caller
/// owns its candidates, preview behavior and domain action after selection.
pub(crate) fn choose<T: SkimItem + Clone>(
    heading: &str,
    items: impl IntoIterator<Item = T>,
) -> Result<Option<T>> {
    let options = SkimOptionsBuilder::default()
        .height("100%")
        .reverse(true)
        .multi(false)
        .no_sort(true)
        .no_mouse(true)
        // Match the configured fzf picker instead of relying on Skim defaults.
        .selector_icon("▌")
        .multi_select_icon("┃")
        .highlight_line(true)
        .ellipsis("··")
        .separator("─")
        .header(heading)
        .color(theme()?)
        // Enable the preview pane. Each item provides its preview directly.
        .preview("")
        .preview_window("right:60%")
        .build()
        .map_err(|error| anyhow::anyhow!("Invalid picker options: {error}"))?;
    let output =
        Skim::run_items(options, items).map_err(|error| anyhow::anyhow!("Picker: {error}"))?;
    if output.is_abort {
        return Ok(None);
    }
    output
        .selected_items
        .first()
        .map(|selected| {
            selected
                .item
                .as_ref()
                .as_any()
                .downcast_ref::<T>()
                .cloned()
                .context("Invalid picker selection type")
        })
        .transpose()
}
