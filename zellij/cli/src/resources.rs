//! Read the Linux host running the helper. No subprocesses or persistent state.
use lane_zellij_protocol::HostSample;
use std::fs;

fn cpu(line: &str) -> Option<(String, (u64, u64))> {
    let mut fields = line.split_whitespace();
    let name = fields.next()?;
    if !name
        .strip_prefix("cpu")?
        .bytes()
        .all(|b| b.is_ascii_digit())
    {
        return None;
    }
    // guest and guest_nice are already included in user and nice.
    let ticks = fields
        .take(8)
        .map(str::parse::<u64>)
        .collect::<Result<Vec<_>, _>>()
        .ok()?;
    let idle = ticks.get(3)? + ticks.get(4).copied().unwrap_or_default();
    Some((name.into(), (ticks.iter().sum(), idle)))
}

fn memory(info: &str) -> Option<u8> {
    let kb = |key| {
        info.lines()
            .find_map(|line| line.strip_prefix(key))?
            .split_whitespace()
            .next()?
            .parse::<u64>()
            .ok()
    };
    let total = kb("MemTotal:")?;
    Some((total.saturating_sub(kb("MemAvailable:")?) * 100).checked_div(total)? as u8)
}

fn disk() -> Option<u8> {
    let mut stat = std::mem::MaybeUninit::uninit();
    // SAFETY: the path is NUL terminated and statvfs initializes stat on success.
    let stat = unsafe {
        if libc::statvfs(c"/".as_ptr(), stat.as_mut_ptr()) != 0 {
            return None;
        }
        stat.assume_init()
    };
    let used = stat.f_blocks.saturating_sub(stat.f_bfree) as u128;
    Some((used * 100).checked_div(used + stat.f_bavail as u128)? as u8)
}

fn network() -> Option<(String, u64, u64)> {
    interface_counters(
        &fs::read_to_string("/proc/net/route").ok()?,
        &fs::read_to_string("/proc/net/dev").ok()?,
    )
}

fn interface_counters(routes: &str, devices: &str) -> Option<(String, u64, u64)> {
    let (_, iface) = routes
        .lines()
        .filter_map(|line| {
            let mut fields = line.split_whitespace();
            let name = fields.next()?;
            if fields.next()? != "00000000" {
                return None;
            }
            Some((fields.nth(4)?.parse::<u32>().ok()?, name))
        })
        .min()?;
    devices.lines().find_map(|line| {
        let (name, data) = line.split_once(':')?;
        if name.trim() != iface {
            return None;
        }
        let mut fields = data.split_whitespace();
        Some((
            iface.into(),
            fields.next()?.parse().ok()?,
            fields.nth(7)?.parse().ok()?,
        ))
    })
}

pub fn sample() -> HostSample {
    let read = |path| fs::read_to_string(path).unwrap_or_default();
    HostSample {
        uptime: read("/proc/uptime")
            .split_whitespace()
            .next()
            .and_then(|t| t.parse().ok())
            .unwrap_or_default(),
        cpu: read("/proc/stat").lines().filter_map(cpu).collect(),
        memory: memory(&read("/proc/meminfo")),
        disk: disk(),
        network: network(),
        gpu: fs::read_dir("/sys/class/drm")
            .into_iter()
            .flatten()
            .flatten()
            .filter_map(|entry| {
                fs::read_to_string(entry.path().join("device/gpu_busy_percent"))
                    .ok()?
                    .trim()
                    .parse::<u8>()
                    .ok()
            })
            .filter(|n| *n <= 100)
            .max(),
    }
}

#[test]
fn excludes_guest_time_and_reclaimable_memory() {
    assert_eq!(
        cpu("cpu0 10 2 3 40 5 1 2 4 8 1"),
        Some(("cpu0".into(), (67, 45)))
    );
    assert_eq!(
        memory("MemTotal: 100 kB\nMemFree: 5 kB\nMemAvailable: 30 kB"),
        Some(70)
    );
}

#[test]
fn uses_the_preferred_default_route_without_counting_bridges() {
    let routes = "eth0 00000000 0100000A 0003 0 0 100 00000000
tun0 00000000 0100000A 0003 0 0 20 00000000
br0 000010AC 00000000 0001 0 0 0 0000FFFF";
    let devices = "br0: 1000 1 2 3 4 5 6 7 2000
eth0: 90 1 2 3 4 5 6 7 80
tun0: 12 1 2 3 4 5 6 7 34";
    assert_eq!(
        interface_counters(routes, devices),
        Some(("tun0".into(), 12, 34))
    );
    assert_eq!(interface_counters("", devices), None);
}
