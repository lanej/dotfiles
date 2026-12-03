use anyhow::{Context, Result};
use serde_json::Value;
use skim::prelude::{
    unbounded, Arc, Event, Skim, SkimItem, SkimItemReceiver, SkimItemSender, SkimOptionsBuilder,
};
use skim::tui::{layout::LayoutTemplate, BorderType};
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
    preview_window: &str,
    needs_preview: impl Fn(&T, usize) -> bool,
) -> Result<Option<T>> {
    let mut options = SkimOptionsBuilder::default()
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
        .preview_window(preview_window)
        .build()
        .map_err(|error| anyhow::anyhow!("Invalid picker options: {error}"))?;
    // Give the list all available space until the focused item needs a preview.
    options.preview_window.hidden = true;
    let (sender, receiver): (SkimItemSender, SkimItemReceiver) = unbounded();
    sender
        .send(
            items
                .into_iter()
                .map(|item| Arc::new(item) as Arc<dyn SkimItem>)
                .collect(),
        )
        .map_err(|error| anyhow::anyhow!("Picker input: {error}"))?;
    drop(sender);
    let mut skim: Skim =
        Skim::init(options, Some(receiver)).map_err(|error| anyhow::anyhow!("Picker: {error}"))?;
    // Skim's global border option also frames the input and list. fzf only
    // frames the preview, so configure that widget through the public API.
    skim.app_mut().preview.border = BorderType::Rounded;
    skim.start();
    skim.init_tui()
        .map_err(|error| anyhow::anyhow!("Picker: {error}"))?;
    tokio::runtime::Runtime::new()?.block_on(async {
        skim.enter()
            .await
            .map_err(|error| anyhow::anyhow!("Picker: {error}"))?;
        // Observe focus and available width after Skim processes each event,
        // including terminal resizes and asynchronous filtering.
        while !skim
            .tick()
            .await
            .map_err(|error| anyhow::anyhow!("Picker: {error}"))?
        {
            let app = skim.app_mut();
            let width = usize::from(app.layout.list_area.width).saturating_sub(2);
            let visible = width > 0
                && app.item_list.count() > 0
                && app
                    .item_list
                    .selected()
                    .is_some_and(|selected| {
                        selected
                            .item
                            .as_ref()
                            .as_any()
                            .downcast_ref::<T>()
                            .is_some_and(|item| needs_preview(item, width))
                    });
            if app.options.preview_window.hidden == visible {
                app.options.preview_window.hidden = !visible;
                app.layout_template =
                    LayoutTemplate::from_options(&app.options, app.header.height());
                let events = skim.event_sender();
                if visible {
                    events.try_send(Event::RunPreview)?;
                }
                events.try_send(Event::Render)?;
            }
        }
        Ok::<(), anyhow::Error>(())
    })?;
    let output = skim.output();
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
