use lane_zellij_protocol::HostSample;
use unicode_width::UnicodeWidthStr;
use zellij_tile::prelude::ModeInfo;

pub fn ssh(mode: &ModeInfo) -> bool {
    mode.remote_client
        .as_deref()
        .is_some_and(|s| s.starts_with("from a terminal, over SSH"))
}

#[derive(Default)]
pub struct Resources {
    last: Option<HostSample>,
    cpu: Option<u8>,
    cores: String,
    rates: Option<(f64, f64)>,
}

fn rate(bytes: f64) -> String {
    for (scale, suffix) in [(1e9, "G"), (1e6, "M"), (1e3, "K")] {
        if bytes >= scale {
            let n = bytes / scale;
            return if n < 10.0 {
                format!("{n:.1}{suffix}")
            } else {
                format!("{n:.0}{suffix}")
            };
        }
    }
    format!("{bytes:.0}B")
}

impl Resources {
    pub fn update(&mut self, now: HostSample) {
        self.cpu = None;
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
                self.cpu = usage("cpu");
                // Keep logical CPUs in numeric order and bound the strip on large hosts.
                if now.cpu.len() <= 33 {
                    let mut ids = now
                        .cpu
                        .keys()
                        .filter_map(|name| name.strip_prefix("cpu")?.parse::<u32>().ok())
                        .collect::<Vec<_>>();
                    ids.sort_unstable();
                    for id in ids {
                        self.cores.push(usage(&format!("cpu{id}")).map_or('·', |n| {
                            ['▁', '▂', '▃', '▄', '▅', '▆', '▇', '█'][n as usize * 8 / 101]
                        }));
                    }
                }
                if let (Some((dev, rx, tx)), Some((prev, r, t))) = (&now.network, &old.network) {
                    if dev == prev && rx >= r && tx >= t {
                        self.rates = Some(((tx - t) as f64 / elapsed, (rx - r) as f64 / elapsed));
                    }
                }
            }
        }
        self.last = Some(now);
    }

    pub fn fit(&self, budget: usize, ascii: bool) -> Vec<(String, Option<u8>)> {
        let Some(sample) = &self.last else {
            return vec![];
        };
        let mut parts = Vec::new();
        let mut room = budget;
        let mut add = |text: String, value| {
            let cost = text.width() + 2;
            if cost > room {
                return false;
            }
            room -= cost;
            parts.push((text, value));
            true
        };
        for (label, value) in [
            ("CPU", self.cpu),
            ("MEM", sample.memory),
            ("DSK", sample.disk),
        ] {
            if let Some(n) = value {
                if !add(format!("{label} {n}%"), Some(n)) {
                    return parts;
                }
            }
        }
        if let Some((up, down)) = self.rates {
            let (u, d) = if ascii {
                ("TX ", "RX ")
            } else {
                ("↑", "↓")
            };
            if !add(format!("{u}{} {d}{}/s", rate(up), rate(down)), None) {
                return parts;
            }
        }
        if let Some(n) = sample.gpu {
            add(format!("GPU {n}%"), Some(n));
        }
        if !ascii && self.cpu.is_some() && !self.cores.is_empty() && self.cores.width() + 2 <= room
        {
            parts.insert(1, (self.cores.clone(), None));
        }
        parts
    }
}
