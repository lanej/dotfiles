//! Presentation of the single status row. Tab identities and attention come from Zellij.
use crate::{
    clipped,
    modules::right_side,
    plain, tab_name,
    theme::{background, foreground},
    State,
};
use std::ops::Range;
use unicode_width::UnicodeWidthStr;
use zellij_tile::prelude::*;

#[derive(Clone, Copy)]
pub(crate) struct Ribbon {
    pub(crate) fg: PaletteColor,
    pub(crate) bg: PaletteColor,
    pub(crate) bold: bool,
}

impl Ribbon {
    pub(crate) fn paint(self, text: &str) {
        print!(
            "\x1b[{};{};{}m{}",
            if self.bold { 1 } else { 22 },
            foreground(self.fg),
            background(self.bg),
            text
        );
    }
}

struct Tab {
    position: usize,
    name: String,
    lock: &'static str,
    mark: &'static str,
    mark_style: Option<Ribbon>,
    zoom: &'static str,
    style: Ribbon,
}

impl Tab {
    fn compact_width(&self) -> usize {
        1 + self.position.to_string().len() + self.mark.trim().width()
    }

    fn width(&self) -> usize {
        // A space on either side, the tab number and colon, and the separator.
        self.name.width()
            + self.position.to_string().len()
            + 4
            + self.lock.width()
            + self.mark.width()
            + self.zoom.width()
    }

    fn draw(
        &self,
        budget: usize,
        previous: PaletteColor,
        edge: PaletteColor,
        ascii: bool,
    ) -> (usize, PaletteColor) {
        let compact_width = self.compact_width();
        if budget < compact_width {
            return (0, previous);
        }
        join(previous, self.style.bg, edge, ascii);
        let fixed = self.width() - self.name.width();
        if budget < fixed {
            let mark = self.mark.trim();
            let position = self.position;
            let trailing_bg = if let Some(mark_style) = self.mark_style {
                self.style.paint(&position.to_string());
                mark_style.paint(mark);
                mark_style.bg
            } else {
                self.style.paint(&format!("{mark}{position}"));
                self.style.bg
            };
            return (compact_width, trailing_bg);
        }
        let name = clipped(&self.name, budget - fixed);
        let inline_mark = if self.mark_style.is_some() {
            ""
        } else {
            self.mark
        };
        let label = format!(
            " {}{}{}{}:{} ",
            self.lock, inline_mark, self.zoom, self.position, name
        );
        self.style.paint(&label);
        if let Some(mark_style) = self.mark_style {
            mark_style.paint(self.mark);
            (label.width() + self.mark.width() + 1, mark_style.bg)
        } else {
            (label.width() + 1, self.style.bg)
        }
    }
}

fn visible_tabs(tabs: &[Tab], active: usize, budget: usize) -> (Range<usize>, usize) {
    let Some(selected) = tabs.get(active) else {
        return (0..0, 0);
    };
    let mut range = active..active + 1;
    let mut used = selected.compact_width();
    loop {
        let next = [range.start.checked_sub(1), Some(range.end)]
            .into_iter()
            .flatten()
            .filter_map(|index| Some((index, tabs.get(index)?.compact_width())))
            .filter(|(_, width)| *width <= budget.saturating_sub(used))
            .min_by_key(|(index, _)| active.abs_diff(*index));
        let Some((index, width)) = next else { break };
        range = range.start.min(index)..range.end.max(index + 1);
        used += width;
    }
    (range, used)
}

// A transition cell is both the preceding tab's point and the next tab's notch.
// Equal fills need an outlined chevron or their shared edge would disappear.
fn join(left: PaletteColor, right: PaletteColor, edge: PaletteColor, ascii: bool) {
    let equal = left == right;
    Ribbon {
        fg: if equal { edge } else { left },
        bg: right,
        bold: false,
    }
    .paint(if ascii {
        ">"
    } else if equal {
        ""
    } else {
        ""
    });
}

// Share the remaining cells between long names after accounting for the short ones.
fn width_limit(widths: &mut [usize], mut cells: usize) -> usize {
    widths.sort_unstable();
    for (i, width) in widths.iter().enumerate() {
        let share = cells / (widths.len() - i);
        if *width >= share {
            return share;
        }
        cells -= width;
    }
    widths.last().copied().unwrap_or_default()
}

fn tab_budgets(
    tabs: &[Tab],
    active: usize,
    active_width: usize,
    space: usize,
) -> impl Iterator<Item = (&Tab, usize)> {
    // Reserve each background tab's number and marker before sharing title space.
    let mut reserved = 0;
    let mut extra_widths = Vec::new();
    for (i, tab) in tabs.iter().enumerate() {
        if i != active {
            let compact = tab.compact_width();
            reserved += compact;
            extra_widths.push(tab.width() - compact);
        }
    }
    let title_space = space.saturating_sub(reserved);
    let active_budget = active_width.min(title_space);
    let limit = width_limit(&mut extra_widths, title_space - active_budget);
    let used: usize = extra_widths.into_iter().map(|width| width.min(limit)).sum();

    tabs.iter().enumerate().map(move |(i, tab)| {
        let budget = if i == active {
            title_space - used
        } else {
            tab.width().min(tab.compact_width() + limit)
        };
        (tab, budget)
    })
}

fn mode_label(mode: InputMode) -> &'static str {
    match mode {
        InputMode::Normal | InputMode::Locked | InputMode::Tmux => "",
        InputMode::Resize => "RESIZE ",
        InputMode::Move => "MOVE ",
        InputMode::Tab => "TAB ",
        InputMode::RenameTab => "RENAME TAB ",
        InputMode::Copy => "COPY ",
        InputMode::Scroll => "SCROLL ",
        InputMode::EnterSearch | InputMode::Search => "SEARCH ",
        _ => "MODE ",
    }
}

fn mode_heading_width(mode: &str) -> usize {
    if mode.is_empty() {
        0
    } else {
        1 + mode.width()
    }
}

fn notice_color(level: &str, colors: &Styling) -> PaletteColor {
    match level {
        "error" => colors.exit_code_error.base,
        "warn" => colors.text_unselected.emphasis_0,
        "success" => colors.exit_code_success.base,
        _ => colors.ribbon_unselected.base,
    }
}

fn counts(counts: &AttentionCounts) -> String {
    [
        (crate::glyphs::ATTENTION, counts.needs_you + counts.failed),
        (crate::glyphs::RUNNING, counts.working),
        (crate::glyphs::SUCCEEDED, counts.done),
    ]
    .into_iter()
    .filter(|(_, n)| *n > 0)
    .map(|(glyph, n)| format!("{glyph}{n}"))
    .collect::<Vec<_>>()
    .join(" ")
}

impl State {
    fn title_is_fixed(&self, tab: &TabInfo) -> bool {
        self.view.session == self.mode.session_name
            && self.view.session.is_some()
            && !tab.name.is_empty()
            && tab.name != format!("Tab #{}", tab.tab_id + 1)
            && self.view.auto_titles.get(&tab.tab_id.to_string()) != Some(&tab.name)
            && !(tab.active && self.mode.mode == InputMode::RenameTab)
    }

    fn bar_tab(&self, tab: &TabInfo) -> Tab {
        use AttentionStatus::*;
        let colors = self.mode.style.colors;
        let surface = colors.text_unselected.background;
        let panes = self.panes.panes.get(&tab.position).into_iter().flatten();
        let mut kinds = panes
            .filter(|p| p.attention.effective_status() == NeedsYou)
            .filter_map(|p| p.attention.detail.kind);
        let status = match tab.attention.status {
            Idle if !tab.attention.muted && tab.has_bell_notification => NeedsYou,
            // Native tab aggregation counts unread output without promoting it to a tab status.
            Idle if !tab.attention.muted && tab.attention.counts.new_output > 0 => NewOutput,
            status => status,
        };
        let mark = match status {
            NeedsYou if kinds.clone().any(|k| k == BlockedKind::Question) => {
                crate::glyphs::QUESTION_MARK
            }
            NeedsYou if kinds.any(|k| k == BlockedKind::Permission) => crate::glyphs::APPROVAL_MARK,
            NeedsYou => crate::glyphs::ATTENTION_MARK,
            Failed => crate::glyphs::FAILED_MARK,
            Done => crate::glyphs::SUCCEEDED_MARK,
            Working => crate::glyphs::RUNNING_MARK,
            NewOutput => crate::glyphs::NEW_OUTPUT_MARK,
            _ => "",
        };
        let style = match status {
            _ if tab.active => Ribbon {
                fg: colors.ribbon_selected.base,
                bg: if tab.is_fullscreen_active {
                    colors.text_unselected.emphasis_0
                } else {
                    colors.ribbon_selected.background
                },
                bold: true,
            },
            NeedsYou => Ribbon {
                fg: surface,
                bg: colors.ribbon_unselected.emphasis_0,
                bold: true,
            },
            Failed => Ribbon {
                fg: surface,
                bg: colors.exit_code_error.base,
                bold: true,
            },
            Working | Done | NewOutput => Ribbon {
                fg: surface,
                bg: match status {
                    Working => colors.text_unselected.emphasis_1,
                    Done => colors.exit_code_success.base,
                    _ => colors.text_unselected.base,
                },
                bold: true,
            },
            _ => Ribbon {
                fg: colors.ribbon_unselected.base,
                bg: colors.frame_selected.background,
                bold: false,
            },
        };
        Tab {
            position: tab.position,
            name: if tab.active && self.mode.mode == InputMode::RenameTab {
                plain(&tab.name)
            } else {
                tab_name(tab, &self.panes)
            },
            lock: if self.title_is_fixed(tab) {
                if self.mode.capabilities.arrow_fonts {
                    "L "
                } else {
                    crate::glyphs::LOCK_MARK
                }
            } else {
                ""
            },
            mark,
            // A failed selected tab keeps its focus fill; render the failure
            // in its own dark segment rather than over the light focus fill.
            mark_style: if tab.active && status == Failed {
                Some(Ribbon {
                    fg: colors.exit_code_error.base,
                    bg: surface,
                    bold: true,
                })
            } else {
                None
            },
            zoom: if !tab.is_fullscreen_active {
                ""
            } else if self.mode.capabilities.arrow_fonts {
                "Z "
            } else {
                crate::glyphs::FULLSCREEN_MARK
            },
            style,
        }
    }

    pub(crate) fn render_bar(&mut self, cols: usize, dimmed: bool) {
        let colors = self.mode.style.colors;
        let surface = colors.text_unselected.background;
        let counts = if self.attention_ready {
            counts(&self.attention.counts)
        } else {
            crate::glyphs::UNKNOWN_COUNTS.into()
        };
        let mode = mode_label(self.mode.mode);
        let session = plain(self.mode.session_name.as_deref().unwrap_or(""));
        let heading_text = format!(" {mode}{session} ");
        let active = self.tabs.iter().position(|tab| tab.active).unwrap_or(0);
        let all_tabs: Vec<_> = self.tabs.iter().map(|t| self.bar_tab(t)).collect();
        let active_width = all_tabs.get(active).map_or(0, |tab| tab.width().min(32));
        let ideal_left = heading_text.width().min(30)
            + 1
            + all_tabs.iter().map(|t| t.width().min(32)).sum::<usize>();
        let compact_left = heading_text.width().min(14) + active_width + 12;
        let right = right_side(
            (&self.view, &self.resources),
            &self.mode,
            &counts,
            self.bar_notice(),
            cols,
            ideal_left,
            compact_left,
        );
        let available = cols - right.width();
        let left = available.saturating_sub(1);
        let active_compact = all_tabs.get(active).map_or(0, Tab::compact_width);
        // Keep the mode visible alongside the selected tab before adding neighbors.
        let mode_space = mode_heading_width(mode).min(left.saturating_sub(active_compact));
        let (visible, compact_width) = visible_tabs(&all_tabs, active, left - mode_space);
        let heading_space = left
            .saturating_sub(active_width.max(12).max(compact_width))
            .max(mode_space);
        let heading = clipped(&heading_text, heading_space.min(30));
        print!("\x1b[{}m", if dimmed { 3 } else { 23 });
        self.draw_heading(&heading, mode);
        let active_in_strip = active - visible.start;
        self.draw_tab_strip(
            &all_tabs[visible],
            active_in_strip,
            active_width,
            heading.width(),
            available,
        );
        right.draw(surface);
        print!("\x1b[0m");
    }

    fn bar_notice(&self) -> Option<(&str, PaletteColor)> {
        let colors = self.mode.style.colors;
        let notification = self.notifications.notice();
        let color = notification.map_or(colors.ribbon_unselected.base, |(level, _)| {
            notice_color(level, &colors)
        });
        let text = self
            .clipboard
            .notice()
            .or_else(|| notification.map(|(_, text)| text));
        text.map(|text| (text, color))
    }

    fn draw_heading(&self, heading: &str, mode: &str) {
        if heading.is_empty() {
            return;
        }
        let colors = self.mode.style.colors;
        let surface = colors.text_unselected.background;
        let mode_end = heading
            .char_indices()
            .nth(mode_heading_width(mode).min(heading.width()))
            .map_or(heading.len(), |(i, _)| i);
        // Only the mode label gets a fill.
        if mode_end > 0 {
            Ribbon {
                fg: surface,
                bg: colors.text_unselected.emphasis_1,
                bold: true,
            }
            .paint(&heading[..mode_end]);
        }
        Ribbon {
            fg: colors.text_unselected.base,
            bg: surface,
            bold: true,
        }
        .paint(&heading[mode_end..]);
    }

    fn draw_tab_strip(
        &mut self,
        tabs: &[Tab],
        active: usize,
        active_width: usize,
        heading_width: usize,
        available: usize,
    ) {
        let colors = self.mode.style.colors;
        let surface = colors.text_unselected.background;
        let edge = colors.ribbon_unselected.base;
        let ascii = self.mode.capabilities.arrow_fonts;

        let tab_space = available.saturating_sub(heading_width + 1);
        let mut used = heading_width;
        let mut previous = surface;
        for (tab, budget) in tab_budgets(tabs, active, active_width, tab_space) {
            let (width, trailing_bg) = tab.draw(budget, previous, edge, ascii);
            if width == 0 {
                continue;
            }
            self.clicks
                .push((used, used + width, tab.position as u32 + 1));
            used += width;
            previous = trailing_bg;
        }
        if used > 0 && used < available {
            join(previous, surface, edge, ascii);
            used += 1;
            if let Some(last) = self.clicks.last_mut() {
                last.1 = used;
            }
        }
        Ribbon {
            fg: edge,
            bg: surface,
            bold: false,
        }
        .paint(&" ".repeat(available - used));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unread_output_marks_only_unmuted_tabs_without_a_stronger_signal() {
        use AttentionStatus::*;
        let state = State::default();
        let mut tab = TabInfo::default();
        assert_eq!(state.bar_tab(&tab).mark, "");

        tab.attention.counts.new_output = 1;
        assert_eq!(state.bar_tab(&tab).mark, crate::glyphs::NEW_OUTPUT_MARK);

        tab.has_bell_notification = true;
        assert_eq!(state.bar_tab(&tab).mark, crate::glyphs::ATTENTION_MARK);

        tab.attention.status = Working;
        assert_eq!(state.bar_tab(&tab).mark, crate::glyphs::RUNNING_MARK);

        tab.attention.status = Idle;
        tab.attention.muted = true;
        assert_eq!(state.bar_tab(&tab).mark, "");
    }

    #[test]
    fn selected_and_failed_tabs_take_their_colors_from_the_running_theme() {
        let mut state = State::default();
        let colors = &mut state.mode.style.colors;
        colors.ribbon_selected.base = PaletteColor::EightBit(17);
        colors.exit_code_error.base = PaletteColor::Rgb((11, 22, 33));
        let mut tab = TabInfo::default();
        tab.attention.status = AttentionStatus::Failed;
        assert_eq!(background(state.bar_tab(&tab).style.bg), "48;2;11;22;33");
        assert!(state.bar_tab(&tab).mark_style.is_none());
        tab.active = true;
        tab.position = 12;
        let active = state.bar_tab(&tab);
        assert_eq!(foreground(active.style.fg), "38;5;17");
        assert_eq!(active.mark.trim(), crate::glyphs::FAILED);
        let failure = active.mark_style.expect("active failure has separate ink");
        assert_eq!(foreground(failure.fg), "38;2;11;22;33");
        assert_eq!(
            failure.bg,
            state.mode.style.colors.text_unselected.background
        );
        assert!(failure.bold);
        let (width, trailing_bg) = active.draw(active.width(), failure.bg, failure.fg, true);
        assert_eq!(width, active.width());
        assert_eq!(trailing_bg, failure.bg);
        let (compact_width, compact_bg) = active.draw(4, failure.bg, failure.fg, true);
        assert_eq!(compact_width, 4);
        assert_eq!(compact_bg, failure.bg);
        assert_eq!(active.draw(3, failure.bg, failure.fg, true).0, 0);
        tab.attention.status = AttentionStatus::Done;
        assert!(state.bar_tab(&tab).mark_style.is_none());
    }

    #[test]
    fn fixed_title_lock_requires_current_ownership_and_a_committed_name() {
        let mut state = State::default();
        state.mode.session_name = Some("work".into());
        state.view.session = Some("work".into());
        state.mode.capabilities.arrow_fonts = false;
        let mut tab = TabInfo {
            tab_id: 4,
            name: "review".into(),
            ..Default::default()
        };
        assert_eq!(state.bar_tab(&tab).lock, crate::glyphs::LOCK_MARK);
        state.mode.capabilities.arrow_fonts = true;
        assert_eq!(state.bar_tab(&tab).lock, "L ");
        state.mode.capabilities.arrow_fonts = false;
        state.view.auto_titles.insert("4".into(), "review".into());
        assert_eq!(state.bar_tab(&tab).lock, "");
        tab.name = "manual".into();
        assert_eq!(state.bar_tab(&tab).lock, crate::glyphs::LOCK_MARK);
        state.mode.mode = InputMode::RenameTab;
        tab.active = true;
        assert_eq!(state.bar_tab(&tab).lock, "");
        tab.active = false;
        tab.name = "Tab #5".into();
        assert_eq!(state.bar_tab(&tab).lock, "");
        tab.name.clear();
        assert_eq!(state.bar_tab(&tab).lock, "");
        tab.name = "manual".into();
        state.view.session = None;
        assert_eq!(state.bar_tab(&tab).lock, "");
    }
}
