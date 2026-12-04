use serde_json::Value;
use std::{fs, process::Command};

fn run(theme: &str, source: &str, language: &str, width: usize) -> std::process::Output {
    let directory = tempfile::tempdir().unwrap();
    let theme_path = directory.path().join("theme.tmTheme");
    let source_path = directory.path().join("fixture");
    fs::write(&theme_path, theme).unwrap();
    fs::write(&source_path, source).unwrap();
    Command::new(env!("CARGO_BIN_EXE_codex-syntax-capture"))
        .args(["--theme", theme_path.to_str().unwrap()])
        .args(["--source", source_path.to_str().unwrap()])
        .args(["--language", language, "--width", &width.to_string()])
        .output()
        .unwrap()
}

const THEME: &str = r##"<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>name</key><string>Capture control</string>
<key>settings</key><array>
<dict><key>settings</key><dict><key>foreground</key><string>#ffffff</string><key>background</key><string>#001122</string></dict></dict>
<dict><key>scope</key><string>constant.language</string><key>settings</key><dict><key>foreground</key><string>#123456</string><key>background</key><string>#aa0000</string><key>fontStyle</key><string>bold italic underline</string></dict></dict>
<dict><key>scope</key><string>string</string><key>settings</key><dict><key>foreground</key><string>#abcdef</string></dict></dict>
</array></dict></plist>
"##;

#[test]
fn custom_theme_uses_native_typography_and_keeps_quoted_booleans_as_strings() {
    let output = run(THEME, "[true, \"true\"]\n", "json", 40);
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let result: Value = serde_json::from_slice(&output.stdout).unwrap();
    let row = result["ansi_rows"][0].as_str().unwrap();
    assert!(row.contains("\x1b[0;38;2;18;52;86;1mtrue"), "{row:?}");
    assert!(row.contains("\x1b[0;38;2;171;205;239mtrue"), "{row:?}");
    assert!(
        !row.contains("48;2;"),
        "Codex leaves the terminal background intact"
    );
    assert_eq!(result["theme"]["name"], "Capture control");
    assert_eq!(result["mode"], "native-component");
    assert_eq!(result["component"], "codex-tui");
    assert_eq!(result["source"]["bytes"], 15);
}

#[test]
fn native_language_alias_and_plain_text_fallback_remain_observable() {
    let direct = run(THEME, "return True\n", "python", 40);
    let alias = run(THEME, "return True\n", "python3", 40);
    assert!(direct.status.success() && alias.status.success());
    let direct: Value = serde_json::from_slice(&direct.stdout).unwrap();
    let alias: Value = serde_json::from_slice(&alias.stdout).unwrap();
    assert_eq!(direct["ansi_rows"], alias["ansi_rows"]);
    let unknown = run(THEME, "return True\n", "not-a-native-language", 40);
    assert!(unknown.status.success());
    let unknown: Value = serde_json::from_slice(&unknown.stdout).unwrap();
    assert_eq!(unknown["ansi_rows"][0], "\x1b[0mreturn True\x1b[0m");
}

#[test]
fn invalid_theme_and_insufficient_width_do_not_emit_capture_evidence() {
    for output in [
        run("invalid theme", "true\n", "json", 40),
        run(THEME, "true\n", "json", 3),
    ] {
        assert!(!output.status.success());
        assert!(output.stdout.is_empty());
        assert!(!output.stderr.is_empty());
    }
}

#[test]
fn object_key_selector_excludes_strings_computed_expressions_and_punctuation() {
    let selector = "meta.object-literal.key.ts - punctuation - meta.array.literal.ts, meta.object-literal.key.ts string.quoted - punctuation - meta.array.literal.ts";
    let rule = format!(
        "<dict><key>scope</key><string>{selector}</string><key>settings</key><dict><key>foreground</key><string>#22aa44</string></dict></dict>"
    );
    let theme = THEME.replace("</array>", &format!("{rule}</array>"));
    let output = run(
        &theme,
        "const map = { return: \"return\", \"quoted\": false };\nconst dynamic = { [computed]: value, [derive(argument)]: value };\n",
        "typescript",
        112,
    );
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let payload: Value = serde_json::from_slice(&output.stdout).unwrap();
    let first = payload["ansi_rows"][0].as_str().unwrap();
    let computed = payload["ansi_rows"][1].as_str().unwrap();
    assert!(first.contains("\x1b[0;38;2;34;170;68mreturn"), "{first:?}");
    assert!(first.contains("\x1b[0;38;2;34;170;68mquoted"), "{first:?}");
    assert!(
        first.contains("\x1b[0;38;2;171;205;239mreturn"),
        "{first:?}"
    );
    assert!(first.contains("\x1b[0;38;2;255;255;255m:"), "{first:?}");
    assert!(!computed.contains("38;2;34;170;68"), "{computed:?}");
}

#[test]
fn annotation_meta_scope_also_matches_ternary_operands() {
    // This is evidence for the exact-version native limitation: a theme cannot
    // color Policy here without also coloring the ternary's condition operand.
    let selector = "meta.function.parameters.annotation.python meta.generic-name.python - meta.function-call, meta.function.annotation.return.python meta.generic-name.python - meta.function-call";
    let rules = format!(
        "<dict><key>scope</key><string>{selector}</string><key>settings</key><dict><key>foreground</key><string>#223344</string></dict></dict><dict><key>scope</key><string>variable.function.python</string><key>settings</key><dict><key>foreground</key><string>#445566</string></dict></dict>"
    );
    let theme = THEME.replace("</array>", &format!("{rules}</array>"));
    let output = run(
        &theme,
        "def describe(value: Policy) -> Policy:\n    pass\ndef alternate(value: Left if condition else Right) -> Policy:\n    pass\ndef computed(value: choose(argument)) -> build(flag):\n    pass\n",
        "python",
        112,
    );
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let payload: Value = serde_json::from_slice(&output.stdout).unwrap();
    let simple = payload["ansi_rows"][0].as_str().unwrap();
    let ternary = payload["ansi_rows"][2].as_str().unwrap();
    let calls = payload["ansi_rows"][4].as_str().unwrap();
    assert!(simple.contains("\x1b[0;38;2;34;51;68mPolicy"), "{simple:?}");
    assert!(
        ternary.contains("\x1b[0;38;2;34;51;68mcondition"),
        "{ternary:?}"
    );
    assert!(calls.contains("\x1b[0;38;2;68;85;102mchoose"), "{calls:?}");
    assert!(calls.contains("\x1b[0;38;2;68;85;102mbuild"), "{calls:?}");
    assert!(
        calls.contains("\x1b[0;38;2;255;255;255margument"),
        "{calls:?}"
    );
    assert!(calls.contains("\x1b[0;38;2;255;255;255mflag"), "{calls:?}");
}
