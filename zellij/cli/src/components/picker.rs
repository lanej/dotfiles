use anyhow::{Context, Result};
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
    let colors = fs::read_to_string(directory.join("skim-5.txt"))
        .context("Cannot read picker theme; run make theme-generate")?;
    Ok(colors.trim().to_owned())
}

#[cfg(test)]
mod native_fixture;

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
        .sync(true)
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
    // Candidates are a complete snapshot. Finish the initial read and match
    // before entering our custom tick loop: Skim 5.9 only starts its periodic
    // matcher retry in run(), so tick() alone can strand late-read candidates.
    if !skim.should_enter() {
        return Ok(None);
    }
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
                && app.item_list.selected().is_some_and(|selected| {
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
