use clap::Parser;
use ratatui::style::{Color, Modifier, Style};
use ratatui::text::Line;
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{fs, path::PathBuf};

// Compile the production files unchanged. Only application services outside this
// component boundary are replaced; reaching one aborts the capture.
#[allow(dead_code)]
#[rustfmt::skip]
#[path = "../vendor/color.rs"]
mod color;
#[allow(dead_code, unused_imports)]
#[rustfmt::skip]
#[path = "../vendor/highlight.rs"]
mod highlight;

mod terminal_palette {
    pub(crate) fn default_bg() -> Option<(u8, u8, u8)> {
        panic!("native capture must resolve its explicit custom theme")
    }
}

mod model_themes {
    pub(crate) const THEMES: &[(&str, &str)] = &[];

    pub(crate) fn resolve(_: &str) -> Option<syntect::highlighting::Theme> {
        panic!("native capture must not select a bundled model theme")
    }
}

#[derive(Parser)]
#[command(about = "Capture Codex's pinned native syntax component without an agent session")]
struct Args {
    #[arg(long)]
    source: PathBuf,
    #[arg(long)]
    language: String,
    #[arg(long)]
    theme: PathBuf,
    #[arg(long, default_value_t = 112)]
    width: usize,
}

fn digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn color_codes(color: Color, foreground: bool) -> String {
    let base = if foreground { 30 } else { 40 };
    match color {
        Color::Reset => (base + 9).to_string(),
        Color::Rgb(r, g, b) => format!("{};2;{r};{g};{b}", base + 8),
        Color::Indexed(index) => format!("{};5;{index}", base + 8),
        Color::Black => base.to_string(),
        Color::Red => (base + 1).to_string(),
        Color::Green => (base + 2).to_string(),
        Color::Yellow => (base + 3).to_string(),
        Color::Blue => (base + 4).to_string(),
        Color::Magenta => (base + 5).to_string(),
        Color::Cyan => (base + 6).to_string(),
        Color::Gray => (base + 7).to_string(),
        Color::DarkGray => (base + 60).to_string(),
        Color::LightRed => (base + 61).to_string(),
        Color::LightGreen => (base + 62).to_string(),
        Color::LightYellow => (base + 63).to_string(),
        Color::LightBlue => (base + 64).to_string(),
        Color::LightMagenta => (base + 65).to_string(),
        Color::LightCyan => (base + 66).to_string(),
        Color::White => (base + 67).to_string(),
    }
}

fn sgr(style: Style) -> String {
    let mut codes = vec!["0".to_string()];
    if let Some(color) = style.fg {
        codes.push(color_codes(color, true));
    }
    if let Some(color) = style.bg {
        codes.push(color_codes(color, false));
    }
    for (modifier, code) in [
        (Modifier::BOLD, "1"),
        (Modifier::DIM, "2"),
        (Modifier::ITALIC, "3"),
        (Modifier::UNDERLINED, "4"),
        (Modifier::SLOW_BLINK, "5"),
        (Modifier::RAPID_BLINK, "6"),
        (Modifier::REVERSED, "7"),
        (Modifier::HIDDEN, "8"),
        (Modifier::CROSSED_OUT, "9"),
    ] {
        if style.add_modifier.contains(modifier) {
            codes.push(code.to_string());
        }
    }
    format!("\x1b[{}m", codes.join(";"))
}

fn ansi_row(line: &Line<'_>) -> String {
    let mut output = String::new();
    for span in &line.spans {
        output.push_str(&sgr(line.style.patch(span.style)));
        output.push_str(span.content.as_ref());
    }
    output.push_str("\x1b[0m");
    output
}

fn capture(args: Args) -> Result<Value, Box<dyn std::error::Error>> {
    if args.width == 0 {
        return Err("width must be positive".into());
    }
    let source_bytes = fs::read(&args.source)?;
    let source = std::str::from_utf8(&source_bytes)?;
    if source
        .chars()
        .any(|ch| ch.is_control() && ch != '\n' && ch != '\r')
    {
        return Err("capture source contains terminal control characters or tabs".into());
    }
    let theme_bytes = fs::read(&args.theme)?;
    let home = tempfile::tempdir()?;
    fs::create_dir(home.path().join("themes"))?;
    fs::write(
        home.path().join("themes/sage-midnight.tmTheme"),
        &theme_bytes,
    )?;
    if let Some(warning) = highlight::set_theme_override(
        Some("sage-midnight".to_string()),
        Some(home.path().to_path_buf()),
    ) {
        return Err(warning.into());
    }
    let theme = highlight::current_syntax_theme();
    let name = theme.name.as_deref().ok_or("custom theme has no name")?;
    let lines = highlight::highlight_code_to_lines(source, &args.language);
    if lines.iter().any(|line| line.width() > args.width) {
        return Err("source exceeds capture width; wrapping is outside this component".into());
    }
    let upstream: Value = serde_json::from_str(include_str!("../upstream.json"))?;
    let source_sha256 = upstream["files"]
        .as_array()
        .ok_or("missing upstream files")?
        .iter()
        .map(|file| {
            Ok((
                file["upstream_path"]
                    .as_str()
                    .ok_or("missing upstream path")?
                    .to_string(),
                file["sha256"].clone(),
            ))
        })
        .collect::<Result<serde_json::Map<String, Value>, &str>>()?;
    Ok(json!({
        "schema": 1,
        "mode": "native-component",
        "component": "codex-tui",
        "surface": "codeblock",
        "language": args.language,
        "width": args.width,
        "source": {"sha256": digest(&source_bytes), "bytes": source_bytes.len()},
        "theme": {"sha256": digest(&theme_bytes), "name": name},
        "native": upstream["native"],
        "upstream": {
            "repository": upstream["repository"],
            "revision": upstream["revision"],
            "source_sha256": source_sha256
        },
        "ansi_rows": lines.iter().map(ansi_row).collect::<Vec<_>>()
    }))
}

fn main() {
    match capture(Args::parse()) {
        Ok(payload) => println!("{payload}"),
        Err(error) => {
            eprintln!("codex syntax capture: {error}");
            std::process::exit(1);
        }
    }
}
