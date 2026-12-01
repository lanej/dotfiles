//! One stable forwarded-agent path per user, with explicit recovery inside a mux.
use crate::util::home;
use anyhow::{bail, Context, Result};
use std::env;
use std::fs;
use std::io::{Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{symlink, DirBuilderExt, FileTypeExt, MetadataExt, PermissionsExt};
use std::os::unix::net::UnixStream;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

fn owned(info: &fs::Metadata) -> bool {
    info.uid() == unsafe { libc::getuid() }
}

fn directory(path: &Path, private: bool) -> Result<()> {
    if !path.try_exists()? {
        let _ = fs::DirBuilder::new().mode(0o700).create(path);
    }
    let info = fs::symlink_metadata(path)?;
    if !info.is_dir() || !owned(&info) || info.mode() & if private { 0o077 } else { 0o022 } != 0 {
        bail!("Unsafe agent directory: {}", path.display());
    }
    Ok(())
}

/// Every remote process selects this path, even before an agent is forwarded.
/// Selection never publishes an inherited socket, including outside a mux.
pub fn select() -> Result<Option<PathBuf>> {
    if !env::var("SSH_CONNECTION").is_ok_and(|s| !s.is_empty()) {
        return Ok(None);
    }
    let ssh = home()?.join(".ssh");
    let dir = ssh.join("dotfiles-agent");
    let link = dir.join("forwarded.sock");
    directory(&ssh, false)?;
    directory(&dir, true)?;
    match fs::symlink_metadata(&link) {
        Ok(info) if !info.is_symlink() || !owned(&info) => {
            bail!("Refusing unmanaged agent path: {}", link.display());
        }
        Ok(_) => {}
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
        Err(error) => return Err(error.into()),
    }
    Ok(Some(link))
}

fn publish(raw: &Path, link: &Path) -> Result<()> {
    let info = fs::symlink_metadata(raw)
        .with_context(|| format!("Inspect incoming SSH agent socket: {}", raw.display()))?;
    if !raw.is_absolute() || !info.file_type().is_socket() || !owned(&info) {
        bail!(
            "Expected an owned raw forwarded SSH agent socket: {}",
            raw.display()
        );
    }
    let staging = tempfile::Builder::new()
        .prefix(".refresh.")
        .permissions(fs::Permissions::from_mode(0o700))
        .tempdir_in(link.parent().context("Missing agent directory")?)?;
    let replacement = staging.path().join("agent.sock");
    symlink(raw, &replacement)?;
    fs::rename(replacement, link)?;
    Ok(())
}

fn live_agent(path: &Path, deadline: Instant) -> Result<bool> {
    let timeout = deadline
        .checked_duration_since(Instant::now())
        .context("Agent discovery timed out")?;
    let socket = socket2::Socket::new(socket2::Domain::UNIX, socket2::Type::STREAM, None)
        .context("Create SSH agent connection")?;
    let address = socket2::SockAddr::unix(path).context("Build SSH agent socket address")?;
    if let Err(error) = socket.connect_timeout(&address, timeout) {
        if matches!(
            error.kind(),
            std::io::ErrorKind::NotFound | std::io::ErrorKind::ConnectionRefused
        ) {
            return Ok(false);
        }
        return Err(error).context("Connect to SSH agent");
    }
    let mut stream = UnixStream::from(std::os::fd::OwnedFd::from(socket));
    stream
        .set_nonblocking(true)
        .context("Set SSH agent nonblocking mode")?;
    // SSH2_AGENTC_REQUEST_IDENTITIES lists public keys without signing or prompting.
    stream
        .write_all(&[0, 0, 0, 1, 11])
        .context("Request SSH agent identities")?;
    let mut header = [0; 4];
    read_agent(&mut stream, &mut header, deadline).context("Read SSH agent response header")?;
    let length = u32::from_be_bytes(header) as usize;
    anyhow::ensure!((5..=262_144).contains(&length), "Invalid agent reply size");
    let mut response = vec![0; length];
    read_agent(&mut stream, &mut response, deadline).context("Read SSH agent identities")?;
    anyhow::ensure!(response[0] == 12, "Expected an identities answer");
    let count = u32::from_be_bytes(response[1..5].try_into()?);
    let mut fields = &response[5..];
    for _ in 0..count {
        for _ in 0..2 {
            anyhow::ensure!(fields.len() >= 4, "Truncated agent identity");
            let length = u32::from_be_bytes(fields[..4].try_into()?) as usize;
            fields = fields
                .get(4..)
                .and_then(|f| f.get(length..))
                .context("Truncated agent identity field")?;
        }
    }
    anyhow::ensure!(fields.is_empty(), "Unexpected agent reply data");
    Ok(true)
}

fn read_agent(stream: &mut UnixStream, mut bytes: &mut [u8], deadline: Instant) -> Result<()> {
    // macOS rejects socket options after peer shutdown, even with buffered replies.
    // Nonblocking reads retain those replies while enforcing one absolute deadline.
    while !bytes.is_empty() {
        anyhow::ensure!(Instant::now() < deadline, "Agent discovery timed out");
        let read = match stream.read(bytes) {
            Ok(read) => read,
            Err(error) if error.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                wait_agent_response(stream, deadline)?;
                continue;
            }
            Err(error) => return Err(error).context("Read SSH agent response"),
        };
        anyhow::ensure!(read != 0, "SSH agent closed before replying");
        bytes = &mut bytes[read..];
    }
    Ok(())
}

fn wait_agent_response(stream: &UnixStream, deadline: Instant) -> Result<()> {
    let mut descriptor = libc::pollfd {
        fd: stream.as_raw_fd(),
        events: libc::POLLIN,
        revents: 0,
    };
    loop {
        let remaining = deadline
            .checked_duration_since(Instant::now())
            .context("Agent discovery timed out")?;
        let timeout = remaining
            .as_millis()
            .saturating_add(1)
            .min(i32::MAX as u128) as i32;
        // SAFETY: descriptor points to one valid pollfd and the stream owns its fd.
        let ready = unsafe { libc::poll(&mut descriptor, 1, timeout) };
        if ready > 0 {
            return Ok(());
        }
        if ready < 0 {
            let error = std::io::Error::last_os_error();
            if error.kind() != std::io::ErrorKind::Interrupted {
                return Err(error).context("Wait for SSH agent response");
            }
        }
    }
}

fn recover(link: &Path, explicit: Option<&Path>) -> Result<()> {
    let mut roots = vec![env::temp_dir(), PathBuf::from("/tmp")];
    roots = roots
        .into_iter()
        .filter_map(|root| root.canonicalize().ok())
        .collect();
    roots.sort();
    roots.dedup();
    recover_from(link, explicit, &roots)
}

fn recover_from(link: &Path, explicit: Option<&Path>, roots: &[PathBuf]) -> Result<()> {
    let deadline = Instant::now() + Duration::from_secs(2);
    if let Some(raw) = explicit {
        anyhow::ensure!(
            live_agent(raw, deadline).with_context(|| format!(
                "SSH agent is unavailable or unconfirmed: {}",
                raw.display()
            ))?,
            "SSH agent is unavailable: {}",
            raw.display()
        );
        return publish(raw, link);
    }
    if live_agent(link, deadline).context("Selected SSH agent could not be checked; selection preserved. Retry or use publish-login --socket PATH")? {
        return Ok(());
    }
    let mut candidates = Vec::new();
    for root in roots {
        for entry in fs::read_dir(root)?.flatten() {
            if !entry.file_name().to_string_lossy().starts_with("ssh-") {
                continue;
            }
            let path = entry.path();
            let Ok(info) = fs::symlink_metadata(&path) else {
                continue;
            };
            if !info.is_dir() || !owned(&info) || info.mode() & 0o077 != 0 {
                continue;
            }
            for socket in fs::read_dir(path)?.flatten() {
                let raw = socket.path();
                let Ok(info) = fs::symlink_metadata(&raw) else {
                    continue;
                };
                if socket.file_name().to_string_lossy().starts_with("agent.")
                    && info.file_type().is_socket()
                    && owned(&info)
                {
                    anyhow::ensure!(
                        Instant::now() < deadline,
                        "SSH agent discovery timed out; use publish-login --socket PATH"
                    );
                    if live_agent(&raw, deadline.min(Instant::now() + Duration::from_millis(200)))
                        .with_context(|| format!("SSH agent status is unconfirmed: {}; selection preserved. Use publish-login --socket PATH", raw.display()))? {
                        candidates.push(raw);
                    }
                }
            }
        }
    }
    anyhow::ensure!(
        Instant::now() < deadline,
        "SSH agent discovery timed out; use publish-login --socket PATH"
    );
    candidates.sort();
    candidates.dedup();
    match candidates.as_slice() {
        [raw] => publish(raw, link),
        [] => bail!("No live SSH agent found; reconnect with SSH agent forwarding enabled, then retry inside this session."),
        _ => bail!("Multiple live SSH agents found; select one with zellij-agent publish-login --socket PATH:\n{}", candidates.iter().map(|p| p.display().to_string()).collect::<Vec<_>>().join("\n")),
    }
}

/// Login hooks publish fresh metadata; mux callers recover without trusting it.
fn publish_login(explicit: Option<&Path>) -> Result<()> {
    let mux = ["ZELLIJ", "TMUX"]
        .iter()
        .any(|key| env::var_os(key).is_some_and(|value| !value.is_empty()));
    if let Some(link) = select()? {
        if mux || explicit.is_some() {
            return recover(&link, explicit);
        }
        let incoming = match env::var_os("SSH_AUTH_SOCK") {
            Some(socket) if Path::new(&socket) == link => env::var_os("DOTFILES_SSH_INCOMING_SOCK"),
            socket => socket,
        };
        if let Some(raw) = incoming
            .filter(|s| !s.is_empty())
            .map(PathBuf::from)
            .filter(|raw| *raw != link)
        {
            publish(&raw, &link)?;
        }
    }
    Ok(())
}

pub fn main(args: &[String]) -> Result<()> {
    match args {
        [op] if op == "init" => {
            if let Some(path) = select()? {
                println!("{}", path.display());
            }
        }
        [op] if op == "publish-login" => publish_login(None)?,
        [op, flag, socket] if op == "publish-login" && flag == "--socket" => {
            publish_login(Some(Path::new(socket)))?
        }
        // Compatibility for installed launchers from the session-scoped setup.
        [op, _session] if matches!(op.as_str(), "refresh" | "refresh-after-attach") => {
            select()?;
        }
        [op] if op == "follow-popup" => {}
        _ => bail!("Usage: zellij-agent init | publish-login [--socket PATH]"),
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::net::UnixListener;

    fn responding(path: &Path) -> std::thread::JoinHandle<()> {
        let listener = UnixListener::bind(path).unwrap();
        std::thread::spawn(move || {
            let (mut connection, _) = listener.accept().unwrap();
            connection
                .set_read_timeout(Some(Duration::from_secs(2)))
                .unwrap();
            let mut request = [0; 5];
            connection.read_exact(&mut request).unwrap();
            assert_eq!(request, [0, 0, 0, 1, 11]);
            connection.write_all(&[0, 0, 0, 5, 12, 0, 0, 0, 0]).unwrap();
        })
    }

    #[test]
    fn isolated_recovery_requires_one_responding_agent() {
        let work = tempfile::tempdir().unwrap();
        let directory = work.path().join("ssh-recovery");
        fs::DirBuilder::new()
            .mode(0o700)
            .create(&directory)
            .unwrap();
        let link = work.path().join("forwarded.sock");
        let expired = work.path().join("expired.sock");
        symlink(&expired, &link).unwrap();
        let roots = [work.path().to_owned()];
        let error = recover_from(&link, None, &roots).unwrap_err();
        assert!(error.to_string().contains("No live SSH agent"), "{error:#}");
        assert_eq!(fs::read_link(&link).unwrap(), expired);

        let first = directory.join("agent.first");
        let server = responding(&first);
        recover_from(&link, None, &roots).unwrap();
        server.join().unwrap();
        assert_eq!(fs::read_link(&link).unwrap(), first);

        fs::remove_file(&link).unwrap();
        symlink(&expired, &link).unwrap();
        fs::remove_file(&first).unwrap();
        let second = directory.join("agent.second");
        let servers = [responding(&first), responding(&second)];
        let error = recover_from(&link, None, &roots).unwrap_err();
        for server in servers {
            server.join().unwrap();
        }
        assert!(
            error.to_string().contains("Multiple live SSH agents"),
            "{error:#}"
        );
        assert_eq!(fs::read_link(&link).unwrap(), expired);
    }

    #[test]
    fn unresponsive_selection_is_preserved() {
        let work = tempfile::tempdir().unwrap();
        let selected = work.path().join("slow.sock");
        let _listener = UnixListener::bind(&selected).unwrap();
        let link = work.path().join("forwarded.sock");
        symlink(&selected, &link).unwrap();
        let error = recover_from(&link, None, &[work.path().to_owned()]).unwrap_err();
        assert!(
            error.to_string().contains("selection preserved"),
            "{error:#}"
        );
        assert!(
            format!("{error:#}").contains("Agent discovery timed out"),
            "{error:#}"
        );
        assert_eq!(fs::read_link(&link).unwrap(), selected);
    }
}
