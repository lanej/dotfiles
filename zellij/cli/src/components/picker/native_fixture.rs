//! A PTY entrypoint for the real component, without a fixture-only product command.
use anyhow::{Context, Result};
use serde::Deserialize;

#[derive(Deserialize)]
struct Fixture {
    heading: String,
    candidates: Vec<Candidate>,
}

#[derive(Deserialize)]
struct Candidate {
    command: String,
}

#[test]
#[ignore = "interactive terminal fixture; run through scripts/test-theme-native.py"]
fn render() -> Result<()> {
    let path = std::env::var_os("DOTFILES_FUZZY_FIXTURE")
        .context("DOTFILES_FUZZY_FIXTURE must name the shared native candidate fixture")?;
    let fixture: Fixture = toml::from_str(&std::fs::read_to_string(path)?)?;
    super::choose(
        &fixture.heading,
        fixture.candidates.into_iter().map(|item| item.command),
        "down:40%",
        |_, _| false,
    )?;
    Ok(())
}
