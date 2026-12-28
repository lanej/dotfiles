use crate::util::{pane_id, session, zellij};
use anyhow::{bail, Context, Result};
use std::time::{Duration, Instant};

pub fn main(args: &[String]) -> Result<()> {
    let [direction] = args else {
        bail!("Usage: zellij-navigate left|down|up|right|previous");
    };
    if !matches!(
        direction.as_str(),
        "left" | "down" | "up" | "right" | "previous"
    ) {
        bail!("Invalid direction");
    }
    if crate::context::provider()? != "zellij" {
        bail!("The calling pane belongs to another multiplexer");
    }
    let source = u32::try_from(pane_id()?)
        .context("Invalid source terminal ID")?
        .to_string();
    let mut action = vec!["action", "focus-from-pane", source.as_str()];
    if direction != "previous" {
        action.push(direction.as_str());
    }
    zellij(
        &session()?,
        &action,
        Instant::now() + Duration::from_secs(2),
    )?;
    Ok(())
}
