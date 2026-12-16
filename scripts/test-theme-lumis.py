#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyte==0.8.2"]
# ///
"""Exercise Lumis through the installed shell viewer and fzf preview."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import pyte

ROOT = Path(__file__).resolve().parents[1]
VIEWER = ROOT / "bin/dotfiles-view"
PREVIEW = ROOT / "bin/dotfiles-preview"
LUA = ROOT / "design-system/fixtures/code.lua"
MARKDOWN = ROOT / "design-system/fixtures/languages/review.md"
SGR = re.compile(rb"\x1b\[[0-9;]*m")


def rendered(env, command, *args, data=None):
    return subprocess.run(
        [str(command), *args], input=data, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=20,
    ).stdout


def assert_color(output, token, expected):
    rgb = ";".join(str(int(expected[i:i + 2], 16)) for i in (1, 3, 5))
    ansi = f"\x1b[38;2;{rgb}m{token}\x1b[".encode()
    assert ansi in output, f"{token}: expected {expected}, got {output!r}"


def assert_emphasis(output, token, expected_color):
    screen = pyte.Screen(80, 10)
    pyte.Stream(screen).feed(output.decode().replace("\n", "\r\n"))
    matches = [(row, line.index(token)) for row, line in enumerate(screen.display) if token in line]
    assert len(matches) == 1, f"{token}: expected one native occurrence, got {matches}"
    row, column = matches[0]
    for cell in (screen.buffer[row][column + offset] for offset in range(len(token))):
        assert cell.fg == expected_color[1:].lower() and cell.bold and cell.italics, (token, cell)


def assert_syntax(output, source, expectations, roles):
    """Check native semantic roles, ordinary typography, and exit precision."""
    assert SGR.sub(b"", output).decode() == source
    lines = source.splitlines()
    screen = pyte.Screen(max(map(len, lines)) + 2, len(lines) + 1)
    pyte.Stream(screen).feed(output.decode().replace("\n", "\r\n"))
    exits = set()
    for anchor, tokens in expectations:
        matches = [(row, line.index(anchor)) for row, line in enumerate(lines) if anchor in line]
        assert len(matches) == 1, (anchor, matches)
        row, start = matches[0]
        for token, role in tokens.items():
            column = start + anchor.index(token)
            for offset in range(len(token)):
                cell = screen.buffer[row][column + offset]
                color = roles["text"][1:].lower() if cell.fg == "default" else cell.fg
                assert color == roles[role][1:].lower(), (anchor, token, role, cell)
                assert not cell.bold and not cell.italics and not cell.underscore, (anchor, cell)
                if role == "syntax.exit":
                    exits.add((row, column + offset))
    if roles["syntax.exit"] != roles["syntax.keyword"]:
        for row, line in enumerate(lines):
            for column, char in enumerate(line):
                cell = screen.buffer[row][column]
                if char.strip() and cell.fg == roles["syntax.exit"][1:].lower():
                    assert (row, column) in exits, ("unexpected exit color", line, column)


def syntax_cases():
    cases = {
        "python": (
            '@annotate(flag=True, disabled=False, reason=None)\ndef decide(value):\n    label = f"label {value}\\n"\n'
            '    try:\n        if value < 0: raise ValueError("return throw raise")\n'
            '        return value\n    except ValueError:\n        raise\n    finally:\n        value = 0\n'
            '    for item in []:\n        if item: break\n        continue\n    yield value\n'
            '# return throw raise\nraw = r"literal \\n"\n'
            'ordinary = thing.remaining\ncalled = thing.remaining(1)\n'
            'exception = ValueError("True False None")\n@Factory()\ndef decorated(): pass\nsentinel\n',
            [("@annotate", {"@": "syntax.annotation", "annotate": "syntax.annotation"}),
             ("disabled=False, reason=None", {"False": "syntax.boolean.false", "None": "syntax.null"}),
             ('f"label {value}\\n"', {"label ": "syntax.string", "\\n": "syntax.escape"}),
             ("{value}", {"{": "syntax.interpolation", "value": "syntax.variable", "}": "syntax.interpolation"}),
             ("raise ValueError", {"raise": "syntax.exit", "ValueError": "syntax.type"}),
             ("return value", {"return": "syntax.exit"}),
             ("        raise", {"raise": "syntax.exit"}),
             ("try:", {"try": "syntax.keyword"}),
             ("except ValueError:", {"except": "syntax.keyword"}),
             ("finally:", {"finally": "syntax.keyword"}),
             ("if item: break", {"if": "syntax.keyword", "break": "syntax.keyword"}),
             ("continue", {"continue": "syntax.keyword"}),
             ("yield value", {"yield": "syntax.keyword"}),
             ('"return throw raise"', {"return throw raise": "syntax.string"}),
             ("# return throw raise", {"return throw raise": "syntax.comment"}),
             ('r"literal \\n"', {"\\n": "syntax.string"}),
             ("ordinary = thing.remaining", {"remaining": "syntax.member"}),
             ("called = thing.remaining(1)", {"remaining": "syntax.function"}),
             ('ValueError("True False None")', {"ValueError": "syntax.type", "True False None": "syntax.string"}),
             ("@Factory()", {"Factory": "syntax.annotation"}),
             ("sentinel", {"sentinel": "syntax.string"})]),
        "typescript": (
            'function decide(value) {\n  try { if (value < 0) throw new Error("return throw raise"); }\n'
            '  catch (error) { return value; }\n  finally { value++; }\n'
            '  for (;;) { if (value) break; continue; }\n'
            '  const object = { return: "raise", throw: "return" };\n  object.throw; object.return;\n}\n'
            '// return throw raise\nfunction* pause() { yield 1; }\n'
            'const result = `label ${value}\\n`;\n'
            'const values = { disabled: false, reason: null, missing: undefined };\n'
            'const labels = "true false null undefined";\n',
            [("throw new Error", {"throw": "syntax.exit", "new": "syntax.operator"}),
             ("return value", {"return": "syntax.exit"}),
             ("try {", {"try": "syntax.keyword"}),
             ("catch (error)", {"catch": "syntax.keyword"}),
             ("finally {", {"finally": "syntax.keyword"}),
             ("break; continue", {"break": "syntax.keyword", "continue": "syntax.keyword"}),
             ("yield 1", {"yield": "syntax.keyword"}),
             ('"return throw raise"', {"return throw raise": "syntax.string"}),
             ("// return throw raise", {"return throw raise": "syntax.comment"}),
             ('`label ${value}\\n`', {"label ": "syntax.string", "\\n": "syntax.escape"}),
             ("${value}", {"${": "syntax.interpolation", "value": "syntax.variable", "}": "syntax.interpolation"}),
             ("disabled: false, reason: null, missing: undefined",
              {"false": "syntax.boolean.false", "null": "syntax.null", "undefined": "syntax.null"}),
             ('"true false null undefined"', {"true false null undefined": "syntax.string"})]),
        "json": (
            '{"enabled": false, "reason": null, "true": "true", "null": "null"}\n',
            [("enabled\": false", {"enabled": "syntax.member", "false": "syntax.boolean.false"}),
             ("reason\": null", {"null": "syntax.null"}),
             ('"true":', {"true": "syntax.member"}),
             (': "true"', {"true": "syntax.string"}),
             (': "null"', {"null": "syntax.string"})]),
        "toml": (
            '[service]\nenabled = false\n"true" = "true"\nlimits.maximum = 2\n'
            '["quoted-section"]\nname = "quoted-section"\n'
            '[[service."rules".deep]]\naction = "retry"\n',
            [("[service]", {"service": "syntax.section"}),
             ("enabled = false", {"enabled": "syntax.member", "false": "syntax.boolean.false"}),
             ('"true" =', {"true": "syntax.member"}),
             ('= "true"', {"true": "syntax.string"}),
             ("limits.maximum", {"limits": "syntax.member", "maximum": "syntax.member", ".": "text"}),
             ('["quoted-section"]', {"quoted-section": "syntax.section"}),
             ('name = "quoted-section"', {"quoted-section": "syntax.string"}),
             ('[[service."rules".deep]]',
              {"service": "syntax.section", "rules": "syntax.section", "deep": "syntax.section", ".": "text"})]),
        "yaml": (
            'service: &defaults\n  enabled: false\n  missing: null\n  absent: ~\n'
            '  uppercase: NULL\n  disabled: FALSE\n  name: "defaults"\n'
            '  "true": "true"\n  "null": "null"\ncopy: *defaults\n',
            [("service: &defaults", {"service": "syntax.member", "&": "syntax.special", "defaults": "syntax.variable.reference"}),
             ("enabled: false", {"false": "syntax.boolean.false"}),
             ("missing: null", {"null": "syntax.null"}),
             ("absent: ~", {"~": "syntax.null"}),
             ("uppercase: NULL", {"NULL": "syntax.null"}),
             ("disabled: FALSE", {"FALSE": "syntax.boolean.false"}),
             ('name: "defaults"', {"defaults": "syntax.string"}),
             ('"true":', {"true": "syntax.member"}),
             (': "true"', {"true": "syntax.string"}),
             (': "null"', {"null": "syntax.string"}),
             ("copy: *defaults", {"*": "syntax.special", "defaults": "syntax.variable.reference"})]),
        "lua": (
            'local function decide(value)\n  if not value then return "return throw raise" end\n'
            '  while value do break end\n  -- return throw raise\nend\n',
            [("then return", {"return": "syntax.exit", "then": "syntax.keyword"}),
             ("if not value", {"if": "syntax.keyword", "not": "syntax.operator"}),
             ("do break end", {"break": "syntax.keyword", "end": "syntax.keyword"}),
             ('"return throw raise"', {"return throw raise": "syntax.string"}),
             ("-- return throw raise", {"return throw raise": "syntax.comment"})]),
        "ruby": (
            'def decide(value)\n  timeout = ENV.fetch("TIMEOUT", DEFAULT_TIMEOUT)\n  symbol = :status\n  label = "label #{value}\\n"\n'
            '  raise "return throw raise" if value\n  throw :stop if value\n'
            '  object.raise; object.throw\n  raise = 1\n  return nil\n  yield value\nend\n',
            [("ENV.fetch", {"ENV": "syntax.constant"}),
             ("DEFAULT_TIMEOUT", {"DEFAULT_TIMEOUT": "syntax.constant"}),
             (":status", {":status": "syntax.symbol"}),
             ('"label #{value}\\n"', {"label ": "syntax.string", "\\n": "syntax.escape"}),
             ("#{value}", {"#{": "syntax.interpolation", "value": "syntax.variable", "}": "syntax.interpolation"}),
             ('raise "return', {"raise": "syntax.exit"}),
             ("throw :stop", {"throw": "syntax.exit"}),
             ("return nil", {"return": "syntax.exit"}),
             ("yield value", {"yield": "syntax.keyword"}),
             ('"return throw raise"', {"return throw raise": "syntax.string"})]),
        "bash": (
            'decide() {\n  if true; then return 0; fi\n'
            '  while true; do break; continue; done\n  echo return throw raise\n'
            '  printf "%s" "return throw raise"\n'
            '  printf "%s" "$name ${name} $(echo ok) $((1 + 2))"\n'
            '  cat <(echo ok)\n}\n# return throw raise\n',
            [("then return 0", {"return": "syntax.exit", "then": "syntax.keyword"}),
             ("break; continue", {"break": "syntax.keyword", "continue": "syntax.keyword"}),
             ('"return throw raise"', {"return throw raise": "syntax.string"}),
             ("$name", {"$name": "syntax.variable.reference"}),
             ("${name}", {"${name}": "syntax.variable.reference"}),
             ("$(echo ok)", {"$(": "syntax.interpolation", ")": "syntax.interpolation"}),
             ("$((1 + 2))", {"$((": "syntax.operator", "))": "syntax.operator"}),
             ("<(echo ok)", {"<(": "syntax.operator", ")": "syntax.operator"}),
             ("# return throw raise", {"return throw raise": "syntax.comment"})]),
        "rust": (
            'fn decide(value: u32) -> u32 {\n  if value > 0 { return value; }\n'
            '  loop { break; }\n  0\n}\n'
            "fn borrow<'a>(value: &'a str) -> &'a str { value }\n"
            "fn walk() { 'scan: loop { break 'scan; } }\n",
            [("return value", {"return": "syntax.exit"}),
             ("loop { break;", {"loop": "syntax.keyword", "break": "syntax.keyword"}),
             ("borrow<'a>", {"'a": "syntax.lifetime"}),
             ("'scan:", {"'scan": "syntax.section"}),
             ("break 'scan", {"break": "syntax.keyword", "'scan": "syntax.section"})]),
        "go": (
            'func decide(value int) int {\n  if value < 0 { return 0 }\n  return value\n}\n',
            [("return 0", {"return": "syntax.exit"}),
             ("return value", {"return": "syntax.exit"}),
             ("if value", {"if": "syntax.keyword"})]),
        "c": (
            'int decide(int value) {\n  if (value) return value;\n  return 0;\n}\n',
            [("return value", {"return": "syntax.exit"}),
             ("return 0", {"return": "syntax.exit"}),
             ("if (value)", {"if": "syntax.keyword"})]),
    }
    source, expectations = cases["bash"]
    cases["zsh"] = (
        source + "quoted=${(q)value}\nliteral='${(q)raw}'\n",
        [*expectations,
         ("${(q)value}", {"value": "syntax.variable.reference"}),
         ("'${(q)raw}'", {"${(q)raw}": "syntax.string"})],
    )
    # Share valid ECMAScript cases; native builtin type scopes are TS-only.
    cases["javascript"] = cases["typescript"]
    source, expectations = cases["typescript"]
    cases["typescript"] = (
        source + 'type Policy = { retries?: number };\nconst typed: Policy = { retries: 1 };\n',
        [*expectations,
         ("retries?: number", {"?:": "syntax.operator", "number": "syntax.type"}),
         ("typed: Policy", {"Policy": "syntax.type"}),
         ("retries: 1", {"1": "syntax.number"})],
    )
    return cases


def main():
    generated = Path(os.environ.get("DOTFILES_THEME_DIR", ROOT / "design-system/generated"))
    palette = json.loads((generated / "colors.json").read_text())
    roles = palette["roles"]
    with tempfile.TemporaryDirectory(prefix="dotfiles-lumis-") as work:
        work = Path(work)
        env = {**os.environ, "DOTFILES_THEME_DIR": str(generated), "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        env.pop("NO_COLOR", None)
        source_data = Path(env.get("LUMIS_DATA_DIR") or
                           str(Path(env.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "lumis"))
        cache = work / "lumis"
        parsers = cache / "parsers"
        parsers.mkdir(parents=True)
        for path in (source_data / "parsers").iterdir():
            if path.is_file():
                shutil.copy2(path, parsers / path.name)
        env["LUMIS_DATA_DIR"] = str(cache)
        configure = [sys.executable, str(ROOT / "scripts/lumis-queries.py")]
        # A cold configure stays offline and leaves absent packages alone.
        cold = work / "cold-lumis"
        subprocess.run([*configure, "--data-dir", str(cold)], env=env, check=True, capture_output=True)
        assert not cold.exists()
        # Retain user query behavior and unknown package metadata while refining.
        python_package = parsers / "python.lumis.json"
        package = json.loads(python_package.read_text())
        original_parser = package["parser"].copy()
        package["userMetadata"] = {"preserve": True}
        package["languages"]["python"]["highlights"] += (
            '\n((identifier) @string (#eq? @string "sentinel"))\n')
        python_package.write_text(json.dumps(package))
        subprocess.run(configure, env=env, check=True, capture_output=True)
        configured = {path.name: path.read_bytes() for path in parsers.glob("*.lumis.json")}
        subprocess.run(configure, env=env, check=True, capture_output=True)
        assert configured == {path.name: path.read_bytes() for path in parsers.glob("*.lumis.json")}
        package = json.loads(python_package.read_text())
        assert package["parser"] == original_parser and package["userMetadata"] == {"preserve": True}
        cases = syntax_cases()
        for language, (source, expectations) in cases.items():
            native = rendered(env, "lumis", "highlight", "--theme", str(generated / "lumis.json"),
                              "--language", language, data=source.encode())
            assert_syntax(native, source, expectations, roles)
            # The wrappers consume the configured native store without applying
            # another color pass or mutating queries during a render.
            assert rendered(env, VIEWER, "--color=always", "--no-pager", "-l", language,
                            "-", data=source.encode()) == native
            if language == "zsh":
                assert rendered(env, PREVIEW, "source", "--language", "zsh", data=source.encode()) == native
            if language in ("python", "typescript"):
                fixture = work / ("exits.py" if language == "python" else "exits.ts")
                fixture.write_text(source)
                numbered = rendered(env, "lumis", "highlight", "--theme", str(generated / "lumis.json"),
                                    "--language", language, "--line-numbers", str(fixture))
                assert rendered(env, PREVIEW, "path", "--", str(fixture)) == numbered
        assert configured == {path.name: path.read_bytes() for path in parsers.glob("*.lumis.json")}
        output = rendered(env, VIEWER, "--color=always", "--paging=never", "--", str(LUA))
        assert SGR.sub(b"", output) == LUA.read_bytes()
        assert_color(output, "greet", roles["syntax.function"])
        assert_color(output, "nil", roles["syntax.null"])
        preview = rendered(env, PREVIEW, "path", "--", str(LUA))
        assert_color(preview, "greet", roles["syntax.function"])
        assert_color(preview, "nil", roles["syntax.null"])

        # Compare the shell and preview entrypoints with the native Markdown renderer.
        native = rendered(env, "lumis", "highlight", "--theme", str(generated / "lumis.json"),
                          "--language", "markdown", str(MARKDOWN))
        assert SGR.sub(b"", native) == MARKDOWN.read_bytes()
        assert rendered(env, VIEWER, "--color=always", "--no-pager", "--", str(MARKDOWN)) == native
        assert rendered(env, PREVIEW, "source", "--", str(MARKDOWN)) == native
        numbered = rendered(env, "lumis", "highlight", "--theme", str(generated / "lumis.json"),
                            "--language", "markdown", "--line-numbers", str(MARKDOWN))
        assert rendered(env, PREVIEW, "path", "--", str(MARKDOWN)) == numbered

        # Italic preserves an enclosing section, strong, or table header color.
        nested = rendered(env, "lumis", "highlight", "--theme", str(generated / "lumis.json"),
                          "--language", "markdown",
                          data=(b"# Heading *nested heading*\n\n**Strong *nested strong* tail**\n\n"
                                b"| *nested header* | Value |\n| --- | --- |\n| row | data |\n"))
        assert_emphasis(nested, "nested heading", roles["markup.heading"])
        assert_emphasis(nested, "nested strong", roles["markup.strong"])
        assert_emphasis(nested, "nested header", roles["markup.table.header"])

        source = b"local unused = nil\n"
        output = rendered(env, VIEWER, "--color=always", "--no-pager", "-l", "lua", "-", data=source)
        assert_color(output, "nil", roles["syntax.null"])
        assert SGR.sub(b"", output) == source
        assert rendered(env, VIEWER, "--plain", "--", str(LUA)) == LUA.read_bytes()
        binary = work / "binary.py"
        binary.write_bytes(b"before\0\xff\x1b[2Jafter")
        for colors in (env, {**env, "NO_COLOR": "1"}):
            notice = rendered(colors, PREVIEW, "path", "--", str(binary))
            assert re.fullmatch(rb"Binary file(?:  [^\s]+)?\n", notice), notice
            assert rendered(colors, PREVIEW, "source", data=binary.read_bytes()) == b"Binary file\n"
        assert rendered(env, VIEWER, "--color=always", "-", data=binary.read_bytes()) == b"Binary file\n"
        assert rendered(env, VIEWER, str(binary)) == binary.read_bytes()
        manual = subprocess.run([str(VIEWER), "--color=always", "-l", "man", "-"], input=b"NAME\n",
                                env=env, capture_output=True, timeout=20)
        assert manual.returncode != 0 and b"native man" in manual.stderr and not manual.stdout, manual
        version = rendered(env, VIEWER, "--version")
        assert version == rendered(env, "lumis", "--version"), version

        fail_bin = work / "fail-bin"
        fail_bin.mkdir()
        lumis = fail_bin / "lumis"
        lumis.write_text(
            "#!/bin/sh\n[ \"$1\" != languages ] || exit 0\n"
            "cat >/dev/null\nprintf 'partial result'\nexit 1\n"
        )
        lumis.chmod(0o755)
        failure_env = {**env, "PATH": str(fail_bin) + os.pathsep + env["PATH"]}
        stdin_flags = ("--color=always", "--no-pager", "-l", "lua", "-")
        assert rendered(failure_env, VIEWER, *stdin_flags, data=source) == source
        file_flags = ("--color=always", "--no-pager", "--line-range=:2", "--", str(LUA))
        assert rendered(failure_env, VIEWER, *file_flags) == b"".join(LUA.read_bytes().splitlines(keepends=True)[:2])
        unknown = subprocess.run(
            [str(VIEWER), "--color=always", "-l", "missinglang", "-"], input=source,
            env=env, capture_output=True, timeout=20,
        )
        assert unknown.returncode != 0 and b"missinglang" in unknown.stderr and not unknown.stdout, unknown
    print(f"PASS Lumis viewer and fzf preview with {palette['theme']}")


if __name__ == "__main__":
    main()
