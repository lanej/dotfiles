use crate::glyphs;
use lane_zellij_protocol::HostSample;
use unicode_width::UnicodeWidthStr;
use zellij_tile::prelude::{ModeInfo, PaletteColor, Styling};

pub fn ssh(mode: &ModeInfo) -> bool {
    mode.remote_client
        .as_deref()
        .is_some_and(|s| s.starts_with("from a terminal, over SSH"))
}

#[derive(Default)]
pub struct Resources {
    last: Option<HostSample>,
    cores: Vec<Option<u8>>,
    rates: Option<(f64, f64)>,
}

fn rate(mut bytes: f64) -> String {
    for suffix in ["B", "K", "M", "G", "T", "P", "E"] {
        // Promote before rounding would produce a fourth digit.
        if bytes.round() < 1000.0 {
            return if suffix != "B" && bytes < 9.95 {
                format!("{bytes:.1}{suffix}")
            } else {
                format!("{bytes:>3.0}{suffix}")
            };
        }
        bytes /= 1000.0;
    }
    "999+".into()
}

impl Resources {
    pub fn update(&mut self, now: HostSample) {
        self.cores.clear();
        self.rates = None;
        if let Some(old) = &self.last {
            let elapsed = now.uptime - old.uptime;
            if elapsed > 0.0 && elapsed <= 10.0 {
                let usage = |id: &str| {
                    let (total, idle) = *now.cpu.get(id)?;
                    let (prev, wait) = *old.cpu.get(id)?;
                    let ticks = total.checked_sub(prev)?;
                    let active = ticks.checked_sub(idle.checked_sub(wait)?)?;
                    Some(((100 * active + ticks / 2).checked_div(ticks)?) as u8)
                };
                let mut ids = now
                    .cpu
                    .keys()
                    .filter_map(|name| Some((name.strip_prefix("cpu")?.parse::<u32>().ok()?, name)))
                    .collect::<Vec<_>>();
                ids.sort_unstable();
                self.cores
                    .extend(ids.into_iter().map(|(_, name)| usage(name)));
                if let (Some((dev, rx, tx)), Some((prev, r, t))) = (&now.network, &old.network) {
                    if dev == prev && rx >= r && tx >= t {
                        self.rates = Some(((tx - t) as f64 / elapsed, (rx - r) as f64 / elapsed));
                    }
                }
            }
        }
        self.last = Some(now);
    }

    pub fn fit(&self, budget: usize, ascii: bool, colors: Styling) -> Vec<(String, PaletteColor)> {
        let Some(sample) = &self.last else {
            return vec![];
        };
        let muted = colors.ribbon_unselected.base;
        let text = colors.text_unselected;
        // High utilization is a load signal. Reserve the error color for failures.
        let load = |n| match n {
            95.. => colors.ribbon_unselected.emphasis_0,
            80.. => text.emphasis_0,
            50.. => text.emphasis_2,
            10.. => text.emphasis_1,
            _ => muted,
        };
        let mut parts = Vec::new();
        let mut room = budget;
        let icon = if ascii { "C" } else { glyphs::CPU };
        if !self.cores.is_empty() && room >= icon.width() + 3 {
            // Group only when necessary. Keep the busiest core in each group
            // visible and distinguish grouped bars from individual cores.
            let grouped = self.cores.len() > room - icon.width() - 2;
            let label = if grouped {
                format!("{icon}+")
            } else {
                format!("{icon} ")
            };
            parts.push((label, muted));
            room -= icon.width() + 2;
            let stride = self.cores.len().div_ceil(room);
            for group in self.cores.chunks(stride) {
                let value = group.iter().flatten().copied().max();
                let bar = match value {
                    None => {
                        if ascii {
                            '?'
                        } else {
                            '·'
                        }
                    }
                    Some(n) => {
                        let index = n as usize * 8 / 101;
                        if ascii {
                            b".:-=+*#@"[index] as char
                        } else {
                            ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'][index]
                        }
                    }
                };
                let color = value.map_or(muted, load);
                if let Some((span, _)) = parts.last_mut().filter(|(_, prev)| *prev == color) {
                    span.push(bar);
                } else {
                    parts.push((bar.to_string(), color));
                }
                room -= 1;
            }
            parts.push((" ".into(), muted));
        }
        let mut add = |fields: Vec<(String, PaletteColor)>| {
            let cost = fields.iter().map(|(s, _)| s.width()).sum::<usize>();
            if cost <= room {
                room -= cost;
                parts.extend(fields);
            }
        };
        let meter = |icon: &str, n| {
            vec![(format!("{icon} "), muted), (format!("{n:>3}% "), load(n))]
        };
        if let Some(n) = sample.memory {
            add(meter(if ascii { "M" } else { glyphs::RAM }, n));
        }
        if let Some((up, down)) = self.rates {
            let (tx, rx) = if ascii { ("TX", "RX") } else { ("↑", "↓") };
            let mut rates = Vec::with_capacity(3);
            if !ascii {
                rates.push((format!("{} ", glyphs::NETWORK), muted));
            }
            rates.extend([
                (format!("{tx}{} ", rate(up)), text.emphasis_3),
                (format!("{rx}{}/s ", rate(down)), text.emphasis_2),
            ]);
            add(rates);
        }
        if let Some(n) = sample.disk {
            add(meter(if ascii { "D" } else { glyphs::DISK }, n));
        }
        if let Some(n) = sample.gpu {
            add(meter(if ascii { "G" } else { glyphs::GPU }, n));
        }
        parts
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rounded_rates_keep_their_units_and_precision() {
        assert_eq!(rate(0.0), "  0B");
        assert_eq!(rate(999.5), "1.0K");
        assert_eq!(rate(9_949.0), "9.9K");
        assert_eq!(rate(9_999.0), " 10K");
        assert_eq!(rate(999_500.0), "1.0M");
    }

    #[test]
    fn resource_columns_stay_put_across_digit_and_unit_changes() {
        let colors = ModeInfo::default().style.colors;
        for ascii in [false, true] {
            let render = |n, up, down, width| {
                let resources = Resources {
                    last: Some(HostSample {
                        memory: Some(n),
                        disk: Some(n),
                        gpu: Some(n),
                        ..Default::default()
                    }),
                    rates: Some((up, down)),
                    ..Default::default()
                };
                resources
                    .fit(width, ascii, colors)
                    .into_iter()
                    .map(|(s, _)| s.width())
                    .collect::<Vec<_>>()
            };
            for width in 0..=50 {
                let baseline = render(100, 1.1e6, 180e3, width);
                assert_eq!(render(9, 0.0, 91e3, width), baseline);
                assert_eq!(render(24, 999.9, 999_999.0, width), baseline);
                assert_eq!(render(80, 9_999.0, 1e12, width), baseline);
            }
        }
    }

    #[test]
    fn a_hot_core_stays_visible_in_numeric_order_and_in_a_group() {
        let mut colors = ModeInfo::default().style.colors;
        let gold = PaletteColor::EightBit(3);
        let orange = PaletteColor::EightBit(9);
        colors.text_unselected.emphasis_0 = gold;
        colors.ribbon_unselected.emphasis_0 = orange;
        colors.text_unselected.emphasis_3 = PaletteColor::EightBit(5);
        colors.text_unselected.emphasis_2 = PaletteColor::EightBit(2);
        let mut resources = Resources::default();
        for t in [1u64, 2] {
            resources.update(HostSample {
                uptime: t as f64,
                cpu: [
                    ("cpu10".into(), (100 * t, 5 * t)),
                    ("cpu2".into(), (100 * t, 20 * t)),
                    ("cpu0".into(), (100 * t, 99 * t)),
                ]
                .into(),
                network: Some(("en0".into(), 100 * t, 200 * t)),
                ..Default::default()
            });
        }
        let spans = resources.fit(80, false, colors);
        let row = spans.iter().map(|(s, _)| s.as_str()).collect::<String>();
        assert!(
            row.contains("▁▇█"),
            "expected CPUs 0, 2, 10 in order: {row}"
        );
        for (s, color) in [
            ("▇", gold),
            ("█", orange),
            ("↑200B ", colors.text_unselected.emphasis_3),
            ("↓100B/s ", colors.text_unselected.emphasis_2),
        ] {
            assert!(
                spans.contains(&(s.to_string(), color)),
                "missing {s} in {color:?}: {spans:?}"
            );
        }
        let grouped = resources.fit(4, false, colors);
        assert!(
            grouped.contains(&("█".into(), orange)),
            "peak disappeared: {grouped:?}"
        );
        for ascii in [false, true] {
            for width in 0..50 {
                let row = resources
                    .fit(width, ascii, colors)
                    .into_iter()
                    .map(|(s, _)| s)
                    .collect::<String>();
                assert!(row.width() <= width, "{row} exceeds {width} cells");
                if ascii {
                    assert!(row.is_ascii(), "{row}");
                }
            }
        }
    }
}
