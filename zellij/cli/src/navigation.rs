use crate::ipc::contract::Direction;
use crate::util::{pane_id, session, target_session};
use anyhow::{bail, Context, Result};
use std::time::{Duration, Instant};

pub fn main(args: &[String]) -> Result<()> {
    let [direction] = args else {
        bail!("Usage: zellij-navigate left|down|up|right|previous");
    };
    let direction = match direction.as_str() {
        "left" => Some(Direction::Left),
        "right" => Some(Direction::Right),
        "up" => Some(Direction::Up),
        "down" => Some(Direction::Down),
        "previous" => None,
        _ => bail!("Invalid direction"),
    };
    if crate::context::provider()? != "zellij" {
        bail!("The calling pane belongs to another multiplexer");
    }
    let source = u32::try_from(pane_id()?).context("Invalid source terminal ID")?;
    let deadline = Instant::now() + Duration::from_secs(2);
    let endpoint = crate::ipc::current_socket()?;
    let fallback;
    let socket = if let Some(path) = endpoint.as_deref() {
        path
    } else {
        fallback = target_session(&session()?)?;
        fallback.socket()?
    };
    crate::ipc::Client {
        socket,
        terminal_id: Some(source),
        deadline,
    }
    .focus_from(source, direction)?;
    Ok(())
}
