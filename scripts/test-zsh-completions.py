#!/usr/bin/env python3
"""Check completion installation and independently exercise native Ctrl-G completion."""
import argparse
import codecs
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import struct
import subprocess
import tempfile
import termios
import time
import tomllib


ROOT = Path(__file__).resolve().parent.parent


def check_fzf_completion(capture_dir):
    """Use the installed bindings and real pinned fzf/fd through a native terminal."""
    for executable in ("zsh", "fzf", "fd"):
        if not shutil.which(executable):
            raise SystemExit(f"Native Ctrl-G check requires {executable} on PATH")
    pinned = tomllib.loads((ROOT / "bootstrap/tools.toml").read_text())["tools"]["fzf"]["version"]
    actual = subprocess.check_output(["fzf", "--version"], text=True).split()[0]
    if actual != pinned:
        raise SystemExit(f"Native Ctrl-G check requires pinned fzf {pinned}; found {actual}")
    spec = importlib.util.spec_from_file_location("native", ROOT / "scripts/test-theme-native.py")
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    palette = json.loads((ROOT / "design-system/generated/colors.json").read_text())
    if capture_dir:
        capture_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fzf-completion-") as temporary:
        work = Path(temporary)
        home, tools = work / "home with spaces", work / "bin"
        home.mkdir()
        tools.mkdir()
        for name in ("zsh", "fzf", "fd", "bash", "awk", "cat", "dirname", "head",
                     "ls", "mkdir", "mktemp", "mv", "rm", "sed", "sort", "tput", "uname"):
            (tools / name).symlink_to(shutil.which(name))
        (home / ".files").symlink_to(ROOT)
        (home / ".profile").write_text('source "$HOME/.files/design-system/generated/shell.sh"\n')
        # The user's fd alias must not show hidden entries before the Ctrl-G toggle.
        (home / ".fzf.zsh").write_text("alias fd='fd --hidden'\n")
        (home / ".zshrc").write_text('''source "$HOME/.files/zsh/zshrc"
PS1='READY> '
RPS1=''
export FZF_DEFAULT_OPTS="$FZF_DEFAULT_OPTS --height=100%"
_fixture_buffer() { print -r -- "$BUFFER" > "$HOME/buffer"; }
zle -N _fixture_buffer
bindkey '^X^T' _fixture_buffer
''')
        project = home / "project"
        spaced = project / "project with spaces"
        for base in (project, spaced):
            base.mkdir(parents=True, exist_ok=True)
            for name in ("visible.txt", ".hidden.txt", "ignored.txt"):
                (base / name).write_text(name + "\n")
            for name in ("visible-dir", ".hidden-dir", "ignored-dir", ".git"):
                (base / name).mkdir()
            (base / ".ignore").write_text("ignored.txt\nignored-dir/\n")
        (project / "outside-only.txt").touch()
        (project / "outside-only-dir").mkdir()
        env = {"HOME": str(home), "ZDOTDIR": str(home), "TMPDIR": str(work),
               "PATH": str(tools), "SHELL": shutil.which("zsh"), "TERM": "xterm-256color",
               "COLORTERM": "truecolor", "LC_ALL": "C.UTF-8",
               "DOTFILES_ZSH_PROMPT": "starship",
               "DOTFILES_THEME_DIR": str(ROOT / "design-system/generated")}
        pid, descriptor = pty.fork()
        if pid == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 130, 0, 0))
            os.chdir(project)
            os.execvpe("zsh", ["zsh", "-d", "-i"], env)
        screen = native.NativeScreen(130, 32)
        screen.write_process_input = lambda data: os.write(descriptor, data.encode())
        stream = native.NativeStream(screen)
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        queries = native.TerminalColorQueries(palette)

        def text():
            return "\n".join(screen.display)

        def choices():
            # Inspect the selectable pane only. The preview also lists hidden files.
            rows = screen.display
            if "│" in rows[0]:
                divider = rows[0].index("│")
                return "\n".join(line[:divider] for line in rows)
            borders = [index for index, line in enumerate(rows)
                       if line.count("─") > 10 and not line.strip(" ─│")]
            return "\n".join(rows[:borders[1] if len(borders) > 1 else screen.lines])

        def has_base_candidate(location):
            candidate = "." if location == "current" else "project with spaces"
            return any(line.lstrip(" >▌").strip() == candidate for line in choices().splitlines())

        def until(predicate, description):
            deadline, stable = time.monotonic() + 10, None
            while time.monotonic() < deadline:
                if select.select([descriptor], [], [], .02)[0]:
                    try:
                        chunk = os.read(descriptor, 65536)
                    except OSError:
                        break
                    for reply in queries.feed(chunk):
                        os.write(descriptor, reply)
                    stream.feed(decoder.decode(chunk))
                if predicate():
                    stable = stable or time.monotonic()
                    if time.monotonic() - stable > .1:
                        return
                else:
                    stable = None
            raise AssertionError(description + "\n" + text())

        def save_frame(name):
            if capture_dir:
                (capture_dir / (name + ".svg")).write_text(
                    native.render_svg(name, native.cells(screen, screen.lines), palette))

        def buffer():
            destination = home / "buffer"
            destination.unlink(missing_ok=True)
            os.write(descriptor, b"\x18\x14")
            until(destination.exists, "Read the shell buffer after completion")
            return destination.read_text().rstrip("\n")

        try:
            until(lambda: "READY> " in text(), "Wait for the real interactive shell")
            for mode in ("path", "directory"):
                for location, prefix in (("current", "./"), ("spaced", "project\\ with\\ spaces/")):
                    command = ("cat " if mode == "path" else "cd ") + prefix
                    visible = "visible.txt" if mode == "path" else "visible-dir"
                    hidden = ".hidden.txt" if mode == "path" else ".hidden-dir"
                    ignored = "ignored.txt" if mode == "path" else "ignored-dir"
                    forbidden = [".git"] + (["outside-only"] if location == "spaced" else [])
                    if mode == "directory":
                        forbidden.append(".txt")
                    os.write(descriptor, command.encode() + b"\x07")
                    until(lambda: f"Complete {mode} >" in choices() and visible in choices()
                          and hidden not in choices() and ignored not in choices(),
                          f"Open {mode} completion from {location}")
                    assert all(name not in choices() for name in forbidden), text()
                    assert mode != "path" or has_base_candidate(location), text()
                    save_frame(f"{mode}-{location}-normal")
                    os.write(descriptor, b"\x07")
                    until(lambda: "[hidden]" in choices() and hidden in choices() and ignored in choices(),
                          f"Show hidden and ignored {mode} candidates from {location}")
                    assert all(name not in choices() for name in forbidden), text()
                    assert mode != "path" or has_base_candidate(location), text()
                    save_frame(f"{mode}-{location}-hidden")
                    os.write(descriptor, b"\x07")
                    until(lambda: "[hidden]" not in choices() and visible in choices()
                          and hidden not in choices() and ignored not in choices(),
                          f"Hide hidden and ignored {mode} candidates again")
                    assert mode != "path" or has_base_candidate(location), text()
                    if mode == "path" and location == "spaced":
                        # Native filtering is asynchronous; accept only its completed frame.
                        os.write(descriptor, b"visible.txt")
                        until(lambda: "project with spaces/visible.txt" in choices()
                              and "visible-dir" not in choices() and not has_base_candidate(location),
                              "Filter to the single visible file before accepting")
                        os.write(descriptor, b"\r")
                        until(lambda: "READY> " in text(), "Accept the path with spaces")
                        assert shlex.split(buffer()) == ["cat", "project with spaces/visible.txt"], text()
                    else:
                        os.write(descriptor, b"\x1b")
                        until(lambda: "READY> " in text(), "Cancel completion")
                        assert buffer() == command, text()
                    os.write(descriptor, b"\x03")
                    until(lambda: screen.display[screen.cursor.y].rstrip() == "READY>", "Clear fixture input")
        finally:
            os.close(descriptor)
            native.stop_child_group(pid)
    print("PASS: native Ctrl-G opens and toggles hidden/ignored candidates both ways for paths and directories; "
          "current/spaced base paths, directory filtering, cancellation and literal acceptance are preserved.")


def check_registration(home, executables, env, make):
    """Register through the real Zsh helper, then reuse that choice from Make."""
    registry = Path(env["XDG_CONFIG_HOME"]) / "dotfiles/completions"
    completions = home / ".zsh/completions"
    registry.write_text("# Keep private entries outside the checkout.\nfd local-fd *\n")

    def tool(name, body):
        path = executables / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def zsh(probe, *, success=True):
        result = subprocess.run([shutil.which("zsh"), "-d", "-i", "-c", probe],
                                cwd=home, env=env, capture_output=True, text=True, timeout=30)
        assert (result.returncode == 0) == success, result.stdout + result.stderr
        return result

    tool("epf", '''case "$*" in
"completions zsh") printf '#compdef epf\\nprint -r -- private-v1\\n' ;;
"completion zsh") printf '#compdef epf\\nprint -r -- private-v2\\n' ;;
*) printf 'not a completion\\n' ;;
esac
''')
    added = zsh('''recomp add epf || exit 20
[[ $_comps[epf] == _epf && $(_epf) == private-v1 ]] || exit 21
''')
    assert added.stderr == "", added.stderr
    assert registry.read_text() == ("# Keep private entries outside the checkout.\n"
                                    "fd local-fd *\nepf epf completions zsh\n")
    stamp = registry.stat().st_mtime_ns
    zsh("recomp add epf")
    assert registry.stat().st_mtime_ns == stamp, "repeat registration must be a no-op"

    # A successful exit with invalid Zsh is not a working generator. Try the
    # singular convention, without leaking the unsuccessful probe's diagnostics.
    tool("simple", '''case "$*" in
"completions zsh") printf '#compdef simple\\n(\\n' ;;
"completion zsh") printf '#compdef simple\\nprint -r -- simple-loaded\\n' ;;
*) exit 7 ;;
esac
''')
    fallback = zsh('''recomp add simple || exit 22
[[ $_comps[simple] == _simple && $(_simple) == simple-loaded ]] || exit 23
''')
    assert fallback.stderr == "", fallback.stderr
    assert "simple simple completion zsh\n" in registry.read_text()

    # Failed additions leave the registry, working completion, and cache intact.
    prior = registry.read_bytes(), (completions / "_epf").read_bytes(), (home / ".zcompdump").read_bytes()
    for request in ["recomp add epf epf invalid", "recomp add missing-tool",
                    "recomp add ../../escape", "recomp add epf epf 'completion zsh'",
                    "recomp unknown"]:
        zsh(request, success=False)
        assert prior == (registry.read_bytes(), (completions / "_epf").read_bytes(),
                         (home / ".zcompdump").read_bytes()), request
    tool("invalid", "printf 'not a completion\\n'\n")
    zsh("recomp add invalid", success=False)
    assert not (completions / "_invalid").exists()
    assert registry.read_bytes() == prior[0]

    # An explicit replacement removes old duplicates but retains other entries
    # and comments. Loading it in this same shell must evict the old function.
    with registry.open("a") as output:
        output.write("epf epf completions zsh\n# Preserve this comment.\n")
    zsh('''autoload -Uz _epf
[[ $(_epf) == private-v1 ]] || exit 24
recomp add epf epf completion zsh || exit 25
[[ $(_epf) == private-v2 ]] || exit 26
''')
    assert sum(line.startswith("epf ") for line in registry.read_text().splitlines()) == 1
    assert "epf epf completion zsh\n" in registry.read_text()
    assert "# Preserve this comment.\n" in registry.read_text()

    tool("cargo", "echo 'the target itself must not be probed' >&2\nexit 7\n")
    tool("rustup", '''case "$*" in
"completions zsh cargo") printf '#compdef cargo\\nprint -r -- cargo-loaded\\n' ;;
"completions zsh") printf '#compdef rustup\\n' ;;
*) exit 7 ;;
esac
''')
    zsh('''recomp add cargo || exit 27
[[ $_comps[cargo] == _cargo && $(_cargo) == cargo-loaded ]] || exit 28
''')
    assert not any(line.startswith("cargo ") for line in registry.read_text().splitlines())
    zsh("recomp add cargo rustup completions zsh cargo")
    assert "cargo rustup completions zsh cargo\n" in registry.read_text()

    # Registry serialization and later Make refreshes must preserve literal args.
    tool("literal", '''[ "$#" = 2 ] && [ "$1" = '*' ] && [ "$2" = '$(touch${IFS}SENTINEL)' ] || exit 7
printf '#compdef literal\\nprint -r -- literal-loaded\\n'
''')
    zsh("recomp add literal literal '*' '$(touch${IFS}SENTINEL)'")
    before = registry.read_bytes()
    make()
    assert registry.read_bytes() == before and not (home / "SENTINEL").exists()
    zsh('''[[ $(_epf) == private-v2 && $(_cargo) == cargo-loaded && $(_literal) == literal-loaded ]] || exit 29
''')

    # Registration cannot overwrite a hand-written completion or detach a
    # user-managed registry symlink. Contending writers fail visibly.
    personal = completions / "_epf"
    personal.write_text("#compdef epf\nprint -r -- personal\n")
    zsh('''recomp add epf || exit 30
[[ $(_epf) == personal ]] || exit 31
''')
    assert personal.read_text() == "#compdef epf\nprint -r -- personal\n"
    lock = registry.with_name("completions.lock")
    lock.mkdir()
    locked = zsh("recomp add epf", success=False)
    assert "registry is locked" in locked.stderr
    lock.rmdir()
    linked = registry.with_name("completions-linked")
    registry.rename(linked)
    registry.symlink_to(linked.name)
    zsh("recomp add epf", success=False)
    assert registry.is_symlink() and linked.read_bytes() == before
    assert not list(completions.glob(".add.*")), "registration must clean staging files"
    print("PASS: recomp add validates, saves, reloads, and safely reuses local generators.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", choices=("installed", "fzf"), default="installed")
    parser.add_argument("--capture-dir", type=Path)
    options = parser.parse_args()
    if options.check == "fzf":
        check_fzf_completion(options.capture_dir)
        return
    with tempfile.TemporaryDirectory(prefix="dotfiles-completions-") as temporary:
        temporary = Path(temporary).resolve()
        home = temporary / "home with spaces"
        executables = temporary / "bin"
        home.mkdir()
        executables.mkdir()
        (home / ".files").symlink_to(ROOT)
        # Only system utilities and the tools installed during this workflow are
        # visible. In particular, setup cannot depend on Python or Zsh itself.
        for name in ("awk", "bash", "cat", "chmod", "cmp", "dirname", "grep",
                     "head", "ln", "mkdir", "mktemp", "mv", "pwd", "readlink", "rm", "sed",
                     "rmdir", "sort", "touch", "tr", "uname"):
            (executables / name).symlink_to(shutil.which(name))
        env = {"HOME": str(home), "ZDOTDIR": str(home), "PATH": str(executables),
               "TERM": "dumb", "LC_ALL": "C", "TMPDIR": str(temporary)}
        command = [shutil.which("make"), "--no-print-directory"]

        def make(target="zsh-completions", *, success=True):
            result = subprocess.run([*command, target], cwd=ROOT, env=env,
                                    capture_output=True, text=True, timeout=30)
            assert (result.returncode == 0) == success, result.stdout + result.stderr
            return result

        make("zsh-config")
        completions = home / ".zsh/completions"
        assert not list(completions.iterdir()), "missing optional tools should be skipped"
        custom = completions / "_gh"
        custom.write_text("#compdef gh\n# My custom completion\n")
        linked_source = home / "custom uv"
        linked_source.write_text("#compdef uv\n# My symlinked completion\n")
        (completions / "_uv").symlink_to(linked_source)
        gh = executables / "gh"
        gh.write_text("#!/bin/sh\necho 'custom gh must not be overwritten' >&2\nexit 1\n")
        gh.chmod(0o755)
        (executables / "uv").symlink_to(gh)
        fd = executables / "fd"
        fd.write_text('''#!/bin/sh
[ "$*" = '--gen-completions zsh' ] || exit 7
printf '#compdef fd\nprint -r -- completion-v1\n'
''')
        fd.chmod(0o755)
        # A work-only tool on PATH is never guessed or generated by default.
        epf = executables / "epf"
        epf.write_text("#!/bin/sh\necho 'unregistered tool must not run' >&2\nexit 1\n")
        epf.chmod(0o755)
        cache = home / ".zcompdump"
        compiled_cache = home / ".zcompdump.zwc"
        cache.write_text("stale")
        compiled_cache.write_text("stale compiled cache")
        preview = subprocess.run([*command, "-n", "zsh-completions"], cwd=ROOT,
                                 env=env, capture_output=True, text=True, timeout=30)
        assert preview.returncode == 0 and cache.exists() and not (completions / "_fd").exists()
        make("zsh-config")
        generated = completions / "_fd"
        assert not (completions / "_epf").exists()
        original = generated.read_bytes()
        stamp = generated.stat().st_mtime_ns
        assert b"completion-v1" in original and not cache.exists() and not compiled_cache.exists()
        assert "My custom" in custom.read_text() and (completions / "_uv").is_symlink()
        assert "My symlinked" in linked_source.read_text()
        cache.write_text("keep unchanged cache")
        make()
        assert generated.read_bytes() == original and generated.stat().st_mtime_ns == stamp
        assert cache.read_text() == "keep unchanged cache", "no-op setup must keep the cache"

        # Register a machine-only tool outside the checkout, then honor XDG.
        registry = home / ".config/dotfiles/completions"
        registry.parent.mkdir(parents=True, exist_ok=True)
        registry.write_text("# Private completions\n\nepf epf completions zsh")
        epf.write_text('#!/bin/sh\n[ "$*" = "completions zsh" ] || exit 7\n'
                       "printf '#compdef epf\\n# Private completion\\n'\n")
        make()
        assert "Private completion" in (completions / "_epf").read_text()
        private_stamp = (completions / "_epf").stat().st_mtime_ns
        xdg = home / "xdg config"
        (xdg / "dotfiles").mkdir(parents=True)
        registry.rename(xdg / "dotfiles/completions")
        env["XDG_CONFIG_HOME"] = str(xdg)
        make()
        assert (completions / "_epf").stat().st_mtime_ns == private_stamp
        # An available private generator does not imply its target is installed.
        private_generator = executables / "epf-generator"
        private_generator.write_text("#!/bin/sh\necho 'missing epf must not generate' >&2\nexit 1\n")
        private_generator.chmod(0o755)
        epf.rename(executables / "epf-hidden")
        (xdg / "dotfiles/completions").write_text("epf epf-generator completions zsh\n")
        make()
        assert (completions / "_epf").stat().st_mtime_ns == private_stamp
        (executables / "epf-hidden").rename(epf)

        # Malformed local names cannot escape the completion directory. Other
        # entries still run, and the last working completion stays untouched.
        registry = xdg / "dotfiles/completions"
        registry.write_text("../../escape epf completions zsh\nepf epf completions zsh\n")
        invalid = make(success=False)
        assert "Invalid completion registration" in invalid.stderr
        assert not (home / "escape").exists()
        assert (completions / "_epf").stat().st_mtime_ns == private_stamp
        registry.write_text("epf epf completions zsh\n")
        cache.write_text("keep unchanged cache")

        # An interrupted/failed generator must not truncate the working file.
        fd.write_text("#!/bin/sh\nprintf '#compdef fd\\npartial\\n'\nexit 1\n")
        failed = make(success=False)
        assert "previous completion kept" in failed.stderr
        assert generated.read_bytes() == original and cache.exists()
        fd.write_text("#!/bin/sh\nexit 0\n")
        empty = make(success=False)
        assert "Invalid or empty" in empty.stderr and generated.read_bytes() == original
        assert not list(completions.glob(".fd.*")), "failed generators must clean staging files"

        # A local override wins once, keeping literal arguments and no-op cache
        # behavior even when the built-in generator would fail.
        local_fd = executables / "local-fd"
        local_fd.write_text('#!/bin/sh\n[ "$#" = 1 ] && [ "$1" = "*" ] || exit 7\n'
                            "printf '#compdef fd\\n# Local fd completion\\n'\n")
        local_fd.chmod(0o755)
        registry.write_text("fd local-fd *\nepf epf completions zsh\n")
        fd.write_text("#!/bin/sh\necho 'built-in override must not run' >&2\nexit 1\n")
        make()
        local_stamp = generated.stat().st_mtime_ns
        cache.write_text("keep local override cache")
        make()
        assert "Local fd completion" in generated.read_text()
        assert generated.stat().st_mtime_ns == local_stamp
        assert cache.read_text() == "keep local override cache"
        registry.write_text("epf epf completions zsh\n")
        fd.write_text("#!/bin/sh\nprintf '#compdef fd\\nprint -r -- completion-v1\\n'\n")
        make()

        # Older fd exposes no generator. Prefer its package's completion, and
        # keep failures visible if neither source can produce a valid file.
        fd.write_text("#!/bin/sh\necho \"error: Found argument '--gen-completions' which wasn't expected\" >&2\nexit 2\n")
        absent = make(success=False)
        assert "no packaged _fd was found" in absent.stderr
        assert generated.read_bytes() == original
        package = temporary / "fd package"
        (package / "bin").mkdir(parents=True)
        fd.rename(package / "bin/fd")
        fd.symlink_to("../fd package/bin/fd")
        package_completion = package / "share/zsh/site-functions/_fd"
        package_completion.parent.mkdir(parents=True)
        package_completion.write_text("#compdef fd\nprint -r -- packaged-fd\n")
        make()
        assert "packaged-fd" in generated.read_text()
        package_stamp = generated.stat().st_mtime_ns
        make()
        assert generated.stat().st_mtime_ns == package_stamp
        # A packaged completion alone must not register an absent target binary.
        fd.unlink()
        make()
        assert generated.stat().st_mtime_ns == package_stamp
        fd.symlink_to("../fd package/bin/fd")
        # Release archives put the completion beside the binary instead.
        (package / "bin/autocomplete").mkdir()
        package_completion.rename(package / "bin/autocomplete/_fd")
        make()
        assert generated.stat().st_mtime_ns == package_stamp
        assert not list(completions.glob(".fd.*")), "fd fallback must clean staging files"
        fd.write_text("#!/bin/sh\necho 'real generator failure' >&2\nexit 1\n")
        unrelated = make(success=False)
        assert "real generator failure" in unrelated.stderr
        assert generated.stat().st_mtime_ns == package_stamp
        # Restore the original generated version for the active-shell refresh.
        fd.write_text("#!/bin/sh\nprintf '#compdef fd\\nprint -r -- completion-v1\\n'\n")
        make()
        cache.write_text("stale cache")

        # Load the real shell configuration with no system optional tools. Avoid
        # profile-driven PATH additions; this workflow is about completions.
        profile = home / ".profile"
        profile.unlink()
        profile.write_text("")
        (executables / "zsh").symlink_to(shutil.which("zsh"))
        cache.unlink()
        fd.write_text("#!/bin/sh\nprintf '#compdef fd\\nprint -r -- completion-v2\\n'\n")
        # Machine-wide completion paths can be group/world-writable. Refresh
        # must ignore those paths without prompting, not disable security checks.
        insecure = home / "insecure-completions"
        insecure.mkdir()
        insecure.chmod(0o777)
        (insecure / "_unsafe").write_text("#compdef unsafe\n")
        probe = '''
[[ $_comps[fd] == _fd ]] || exit 10
[[ $(_fd) == completion-v1 ]] || exit 11
fpath=( "$HOME/insecure-completions" $fpath )
recomp || exit 12
[[ -z $_comps[unsafe] ]] || exit 16
[[ $_comps[fd] == _fd ]] || exit 13
[[ $(_fd) == completion-v2 ]] || exit 14
[[ -f $HOME/.zcompdump ]] || exit 15
print -r -- READY
'''
        refreshed = subprocess.run([shutil.which("zsh"), "-d", "-i", "-c", probe],
                                   cwd=home, env=env, capture_output=True, text=True, timeout=30)
        assert refreshed.returncode == 0, refreshed.stdout + refreshed.stderr
        assert refreshed.stdout.endswith("READY\n") and refreshed.stderr == "", refreshed
        assert not (home / ".local/share/fzf-tab").exists(), "recomp must not install plugins"
        assert not (home / ".ssh/agent-env").exists(), "setup must not start shell services"
        print("PASS: installed completions refresh safely and recomp reloads the active shell.")
        check_registration(home, executables, env, make)


if __name__ == "__main__":
    main()
