#!/usr/bin/env python3
"""Exercise Zsh startup, optional integrations, and transient prompt redraws."""
import fcntl
import os
from pathlib import Path
import pty
import pwd
import re
import select
import shlex
import shutil
import signal
import struct
import subprocess
import tempfile
import termios
import time


ROOT = Path(__file__).resolve().parent.parent


def test_picker_options(env, executables):
    script = '''
# The picker is cancelled at the external fzf boundary; redraws need no live ZLE.
zle() { :; }
printf '%s\\0' "$FZF_ALT_C_OPTS" "$FZF_CTRL_T_OPTS" "$FZF_CTRL_R_OPTS" > "$TMPDIR/widget-defaults"
capture_picker() {
    local -a binding
    binding=(${(z)$(bindkey "$1")})
    export FZF_OPTIONS_CAPTURE="$TMPDIR/$2"
    rm -f "$FZF_OPTIONS_CAPTURE"
    "${binding[2]}"
    [[ -s $FZF_OPTIONS_CAPTURE ]] || exit 40
}
# Common options can change after login, including a theme reload.
export FZF_DEFAULT_OPTS="$FZF_DEFAULT_OPTS --height=47% --header='Live options'"
capture_picker '^U' directory-fresh
capture_picker '^O' file-fresh
# Old exported widget options survive into non-login child shells.
export FZF_ALT_C_OPTS="$FZF_ALT_C_OPTS --color=dark,fg:#D8DEE9,bg:#2E3440"
export FZF_CTRL_T_OPTS="$FZF_CTRL_T_OPTS --color=dark,fg:#D8DEE9,bg:#2E3440"
capture_picker '^U' directory-stale
capture_picker '^O' file-stale
'''

    def controlling_terminal():
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    def values(options, flag):
        return [option.partition("=")[2] if option.startswith(flag + "=")
                else options[index + 1]
                for index, option in enumerate(options)
                if option == flag or option.startswith(flag + "=")]

    active_color = (ROOT / "design-system/generated/fzf.txt").read_text().strip().removeprefix("--color=")
    inherited = {variable: "--color=dark,fg:#D8DEE9,bg:#2E3440"
                 for variable in ("FZF_DEFAULT_OPTS", "FZF_ALT_C_OPTS", "FZF_CTRL_T_OPTS", "FZF_CTRL_R_OPTS")}
    for login, optional_renderers in ((True, True), (False, True), (False, False)):
        for name in ("eza", "lumis"):
            executable = executables / name
            if optional_renderers:
                executable.write_text("#!/bin/sh\nexit 0\n")
                executable.chmod(0o755)
            else:
                executable.unlink()
        master, slave = pty.openpty()
        try:
            result = subprocess.run(
                [shutil.which("zsh"), "-d", "-i", *(["-l"] if login else []), "-c", script],
                cwd=env["HOME"], env={**env, **inherited}, stdin=slave, capture_output=True, text=True,
                preexec_fn=controlling_terminal, timeout=15,
            )
        finally:
            os.close(master)
            os.close(slave)
        assert result.returncode == 0 and result.stderr == "", (login, optional_renderers, result)
        defaults = (Path(env["TMPDIR"]) / "widget-defaults").read_bytes().decode().split("\0")[:-1]
        # File and directory widgets use the shared dispatcher even when
        # optional syntax and directory renderers are not installed.
        for options, expected in zip(defaults, (True, True, optional_renderers)):
            parsed = shlex.split(options)
            assert all(color == active_color for color in values(parsed, "--color")), options
            assert bool(values(parsed, "--preview")) == expected, options
        for options in defaults[:2]:
            assert "dotfiles-preview" in values(shlex.split(options), "--preview")[-1]
            assert " path -- {}" in values(shlex.split(options), "--preview")[-1]
        for name in ("directory-fresh", "file-fresh", "directory-stale", "file-stale"):
            recorded = (Path(env["TMPDIR"]) / name).read_bytes().decode().split("\0")[:-1]
            options = shlex.split(recorded[0]) + recorded[1:]
            assert values(options, "--color")[-1] == active_color, (name, options)
            assert values(options, "--height")[-1] == "47%", (name, options)
            assert values(options, "--header")[-1] == "Live options", (name, options)
            bindings = ",".join(values(options, "--bind"))
            for binding in ("ctrl-j:preview-down", "ctrl-k:preview-up", "ctrl-/:toggle-preview"):
                assert binding in bindings, (name, bindings)
            assert "dotfiles-preview" in values(options, "--preview")[-1], (name, options)
            assert " path -- " in values(options, "--preview")[-1], (name, options)
            if name.startswith("file-"):
                assert values(options, "--tiebreak")[-1] == "index", (name, options)
                assert "ctrl-o:transform:" in bindings, (name, bindings)
            else:
                assert "ctrl-u:transform:" in bindings, (name, bindings)


def test_transient_prompt(temporary, env, executables):
    home = temporary / "prompt-home"
    project = home / "projects" / "field-notes"
    project.mkdir(parents=True)
    (home / ".zshrc").symlink_to(ROOT / "zsh/zshrc")
    git = shutil.which("git")
    git_gate = temporary / "hold-prompt-git"
    git_gate.touch()
    git_scans = temporary / "prompt-git-scans"
    git_scans.touch()
    git_command = executables / "git"
    git_command.write_text(
        "#!/bin/sh\n"
        f"gate={shlex.quote(str(git_gate))}\n"
        f"scans={shlex.quote(str(git_scans))}\n"
        'if [ "$1 $2" = "--no-optional-locks status" ]; then\n'
        '    printf "%s\\n" "$PWD" >> "$scans"\n'
        '    while [ -e "$gate" ]; do /bin/sleep 0.02; done\n'
        "fi\n"
        f'exec {shlex.quote(git)} "$@"\n'
    )
    git_command.chmod(0o755)
    shortpath = executables / "shortpath"
    shortpath.write_text("#!/bin/sh\n"
                         '[ "$PWD" = "$HOME" ] && [ "$*" = "--null -- projects/field-notes" ] || exit 1\n'
                         "printf 'proj/field-notes\\0'\n")
    shortpath.chmod(0o755)

    def git_run(*args, cwd=project, check=True):
        return subprocess.run(
            [git, "-c", "user.name=Prompt fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=cwd, check=check, capture_output=True,
        )

    git_run("init", "-qb", "main")
    (project / "changed.md").write_text("Original\n")
    (project / "mixed.md").write_text("Original\n")
    git_run("add", ".")
    git_run("commit", "-qm", "Start")
    git_run("switch", "-qc", "upstream")
    git_run("commit", "--allow-empty", "-qm", "Upstream change")
    git_run("switch", "-q", "main")
    git_run("commit", "--allow-empty", "-qm", "Local change")
    git_run("branch", "--set-upstream-to=upstream")
    (project / "mixed.md").write_text("Staged\n")
    git_run("add", "mixed.md")
    (project / "mixed.md").write_text("Working copy\n")
    (project / "changed.md").write_text("Updated\n")
    (project / "another\nline.md").write_text("New\n")
    other = home / "other"
    git_run("init", "-qb", "other", str(other))
    retired_prompt = executables / "starship"
    retired_prompt.write_text('#!/bin/sh\ntouch "$HOME/starship-invoked"\nexit 1\n')
    retired_prompt.chmod(0o755)
    shell = shutil.which("zsh")
    child, terminal = pty.fork()
    if child == 0:
        os.chdir(project)
        os.execve(shell, [shell, "-d", "-i"], {
            **env, "HOME": str(home), "ZDOTDIR": str(home), "TERM": "xterm-256color",
            "DOTFILES_THEME_DIR": str(ROOT / "design-system/generated"),
            "DOTFILES_ZSH_PROMPT": "starship",
        })

    escape = re.compile(rb"\x1b(?:\[[0-?]*[ -/]*[@-~]|\([A-Za-z0-9])")

    def read_until(marker=b"\x1b[?2004h", *, output=b"", plain=False):
        deadline = time.monotonic() + 5
        while marker not in (escape.sub(b"", output) if plain else output):
            remaining = deadline - time.monotonic()
            assert remaining > 0 and select.select([terminal], [], [], remaining)[0], output
            chunk = os.read(terminal, 65536)
            assert chunk, output
            output += chunk
        return output

    def has_error_color(output):
        return b"\x1b[91m" in output or b"\x1b[38;5;9m" in output

    def refresh_git(expected):
        os.write(terminal, b"true\r")
        ready = read_until()
        return read_until(expected.encode(), output=ready.split(b"\x1b[?2004h", 1)[1], plain=True)

    try:
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 84, 0, 0))
        waiting = read_until()
        assert b"~/proj/field-notes" in waiting and b"main" not in waiting, waiting
        os.write(terminal, b"print pending-fixture")
        read_until(b"print pending-fixture")
        git_gate.unlink()
        expected = "~/proj/field-notes  main 1 1 1+ 2 1".encode()
        initial = read_until(expected, plain=True)
        username = pwd.getpwuid(os.geteuid()).pw_name.encode() + b"@"
        plain = escape.sub(b"", initial)
        assert expected in plain and username not in plain, initial
        assert b"\x1b[48;" not in initial.split(b"~/proj/field-notes", 1)[0], initial
        branch_boundary = initial.split(b"~/proj/field-notes", 1)[1]
        assert re.match(
            rb"(?:\x1b\[[0-9;]*m)*\x1b\[38;(?P<fill>[0-9;]+)m\x1b\[7m"
            + "".encode() + rb"\x1b\[27m(?:\x1b\[[0-9;]*m)*\x1b\[48;(?P=fill)m ",
            branch_boundary,
        ), initial
        assert not has_error_color(initial), initial
        os.write(terminal, b"\r")
        pending = read_until()
        assert b"\npending-fixture\n" in escape.sub(b"", pending).replace(b"\r", b""), pending
        read_until(expected, output=pending, plain=True)

        os.write(terminal, b"false\r")
        after_failure = read_until(expected, output=read_until(), plain=True)
        plain = escape.sub(b"", after_failure)
        assert b"$ false" in plain, after_failure
        assert plain.count(expected) == 1, after_failure
        assert has_error_color(after_failure.rsplit(b"~/proj/field-notes", 1)[-1]), after_failure
        shortpath.unlink()
        os.write(terminal, b"true\r")
        after_success = read_until(" main".encode(), output=read_until(), plain=True)
        assert b"~/projects/field-notes" in after_success, after_success
        live_prompt = after_success.rsplit(b"~/projects/field-notes", 1)[-1]
        assert b"main" in live_prompt and not has_error_color(live_prompt), after_success
        os.write(terminal, b"print aborted-fixture")
        read_until(b"print aborted-fixture")
        os.write(terminal, b"\x03")
        read_until()
        os.write(terminal, b'print -r -- "$ZLE_LINE_ABORTED"\r')
        after_abort = read_until(" main".encode(), output=read_until(), plain=True)
        plain = escape.sub(b"", after_abort)
        assert b'$ print -r -- "$ZLE_LINE_ABORTED"' in plain, after_abort
        assert b"print aborted-fixture" in plain, after_abort
        assert b"~/projects/field-notes" in plain, after_abort
        os.write(terminal, b"cd ~\r")
        outside_git = read_until()
        plain = escape.sub(b"", outside_git)
        assert b"\r~\r\n$ " in plain, outside_git
        assert all(glyph.encode() not in plain for glyph in ("", "", "")), outside_git

        git_run("branch", "synced", "HEAD")
        git_run("branch", "--set-upstream-to=synced")
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 52, 0, 0))
        os.write(terminal, b"SSH_CONNECTION=fixture; cd ~/projects/field-notes\r")
        files = " main 1+ 2 1".encode()
        remote = read_until("1".encode(), output=read_until(), plain=True)
        plain = escape.sub(b"", remote)
        ahead = "".encode()
        behind = "".encode()
        remote_line = next((line for line in plain.splitlines() if "1".encode() in line), b"")
        short, full = subprocess.check_output(
            [shell, "-d", "-c", "print -P '%m|%M'"], env=env
        ).strip().split(b"|")
        separator = " ".encode()
        assert any(remote_line.startswith(username + host + separator)
                   for host in (short, full)), remote
        # Git may still show the cached divergent state until its async scan completes.

        # Exercise the explicit width fallback even when this test host has
        # no DNS suffix (where %m and %M render identically).
        for width, expected in ((35, b"@%m"), (160, b"@%M")):
            command = (f'COLUMNS={width}; _dotfiles_prompt_ssh_identity; '
                       'print -r -- "HOSTMODE:$_dotfiles_prompt_ssh_prefix"; COLUMNS=52\r')
            os.write(terminal, command.encode())
            probe = read_until()
            lines = escape.sub(b"", probe).replace(b"\r", b"").splitlines()
            assert any(line.startswith(b"HOSTMODE:") and expected in line
                       for line in lines), probe

        # A live resize must refresh the identity choice without requiring
        # a new shell or losing the directory and Git chevrons.
        fcntl.ioctl(terminal, termios.TIOCSWINSZ, struct.pack("HHHH", 18, 160, 0, 0))
        os.kill(child, signal.SIGWINCH)
        os.write(terminal, b'print -r -- "PROMPT_WIDTH:$_dotfiles_prompt_columns"\r')
        resized = read_until(b"PROMPT_WIDTH:160", plain=True)
        plain = escape.sub(b"", resized)
        assert b"PROMPT_WIDTH:160" in plain, resized
        assert b"~/projects/field-notes" in plain, resized
        assert " main".encode() in plain, resized
        # Drain the prompt after the resize probe before issuing a new command.
        read_until(output=resized.split(b"PROMPT_WIDTH:160", 1)[1])
        stable = refresh_git(" main 1+ 2 1")
        stable_line = next((line for line in escape.sub(b"", stable).splitlines()
                            if files in line), b"")
        assert stable_line and ahead not in stable_line and behind not in stable_line, stable

        os.write(terminal, b"unset SSH_CONNECTION\r")
        local = read_until(files, output=read_until(), plain=True)
        assert username not in escape.sub(b"", local), local
        assert b"~/projects/field-notes" in escape.sub(b"", local), local

        git_gate.touch()
        os.write(terminal, b"true\r")
        read_until()
        os.write(terminal, b"cd ~/other\r")
        waiting = read_until()
        assert b"~/other" in waiting and b"main" not in waiting, waiting
        git_gate.unlink()
        newest = read_until(" other".encode(), output=waiting, plain=True)
        assert " main".encode() not in newest, newest

        conflict = other / "conflict.md"
        conflict.write_text("Original\n")
        git_run("add", "conflict.md", cwd=other)
        git_run("commit", "-qm", "Initial content", cwd=other)
        git_run("switch", "-qc", "topic", cwd=other)
        conflict.write_text("Topic\n")
        git_run("commit", "-qam", "Topic edit", cwd=other)
        (other / "second.md").write_text("Second topic edit\n")
        git_run("add", "second.md", cwd=other)
        git_run("commit", "-qm", "Second topic commit", cwd=other)
        git_run("switch", "-q", "other", cwd=other)
        conflict.write_text("Main\n")
        git_run("commit", "-qam", "Main edit", cwd=other)

        merge = git_run("merge", "topic", cwd=other, check=False)
        assert merge.returncode == 1, merge
        refresh_git(" other  1 1+")
        conflict.write_text("Resolved\n")
        git_run("add", "conflict.md", cwd=other)
        refresh_git(" other  2+")
        git_run("merge", "--abort", cwd=other)
        refresh_git(" other")

        git_run("switch", "-q", "topic", cwd=other)
        rebase = git_run("rebase", "other", cwd=other, check=False)
        assert rebase.returncode == 1, rebase
        refresh_git(" 󱓍 1")
        git_run("rebase", "--abort", cwd=other)
        refresh_git(" topic")

        git_run("switch", "-q", "other", cwd=other)
        pick = git_run("cherry-pick", "topic~2..topic", cwd=other, check=False)
        assert pick.returncode == 1, pick
        refresh_git(" other 󱁂 1")
        conflict.write_text("Resolved\n")
        git_run("add", "conflict.md", cwd=other)
        git_run("commit", "--no-edit", cwd=other)
        refresh_git(" other 󱁂")
        git_run("cherry-pick", "--continue", cwd=other)
        refresh_git(" other")

        bulk = other / "bulk"
        bulk.mkdir()
        for index in range(999):
            (bulk / str(index)).touch()
        refresh_git(" other 999")
        (bulk / "999").touch()
        refresh_git(" other 1K")
        (bulk / "1000").touch()
        refresh_git(" other 1K+")
        git_run("add", "bulk", cwd=other)
        refresh_git(" other 1K+ +")

        scans_before_burst = len(git_scans.read_text().splitlines())
        (other / "new.md").touch()
        git_gate.touch()
        for _ in range(3):
            os.write(terminal, b"true\r")
            ready = read_until()
            assert " other 1K+ +".encode() in escape.sub(b"", ready), ready
        git_gate.unlink()
        read_until(" other 1K+ + 1".encode(), plain=True)
        scans = git_scans.read_text().splitlines()
        assert scans[scans_before_burst:] == [str(other)], scans[scans_before_burst:]

        os.write(terminal, b"GIT_DIR=''\r")
        unexported = read_until()
        assert " other".encode() in escape.sub(b"", unexported), unexported
        os.write(terminal, b"export GIT_DIR\r")
        override = read_until()
        assert " other".encode() not in escape.sub(b"", override), override
        (other / "newer.md").touch()
        os.write(terminal, b"unset GIT_DIR\r")
        read_until(" other 1K+ + 2".encode(), output=read_until(), plain=True)
    finally:
        git_gate.unlink(missing_ok=True)
        os.close(terminal)
        try:
            os.kill(child, signal.SIGTERM)
        except ProcessLookupError:
            pass
        os.waitpid(child, 0)
    assert not (home / "starship-invoked").exists(), "Retired prompt was invoked"


def test_completion_cache(temporary, env):
    zdotdir = temporary / "completion startup"
    completions = zdotdir / "completions"
    completions.mkdir(parents=True)
    (zdotdir / ".zshrc").symlink_to(ROOT / "zsh/zshrc")
    environment = {**env, "ZDOTDIR": str(zdotdir), "ZSH_COMPLETIONS": str(completions)}
    completion = completions / "_fixture"
    cache = zdotdir / ".zcompdump"

    def registered():
        result = subprocess.run(
            [shutil.which("zsh"), "-d", "-i", "-c",
             'print -r -- "${_comps[oldfixture]-}|${_comps[newfixture]-}"'],
            cwd=zdotdir, env=environment, capture_output=True, text=True, timeout=15)
        assert result.returncode == 0 and result.stderr == "", result
        return result.stdout.strip()

    completion.write_text("#compdef oldfixture\n")
    assert registered() == "_fixture|" and cache.is_file()
    completion.write_text("#compdef newfixture\n")
    assert registered() == "_fixture|", "a fresh cache should be reused"
    expired = time.time() - 48 * 3600
    os.utime(cache, (expired, expired))
    assert registered() == "|_fixture", "an expired cache must discover changed registrations"
    assert cache.stat().st_mtime > time.time() - 24 * 3600, "refresh should renew the cache"


def test_lazy_nvm(temporary, env):
    home = temporary / "nvm home"
    home.mkdir()
    for name in ("zshenv", "zshrc", "zlogin"):
        (home / ("." + name)).symlink_to(ROOT / "zsh" / name)
    environment = {**env, "HOME": str(home), "ZDOTDIR": str(home)}
    nvm = home / ".nvm"
    nvm.mkdir()
    (nvm / "nvm.sh").write_text('''(( ++_fixture_nvm_loads ))
nvm() {
    (( $# == 3 )) && [[ $1 == run && -z $2 && $3 == 'two words' ]]
}
''')
    (nvm / "bash_completion").write_text('_fixture_nvm_completion=loaded\n')
    probe = '''
(( ! ${_fixture_nvm_loads:-0} )) || exit 30
nvm run "" "two words" || exit 31
[[ $_fixture_nvm_loads == 1 && $_fixture_nvm_completion == loaded ]] || exit 32
source "$HOME/.zlogin"
nvm run "" "two words" || exit 33
[[ $_fixture_nvm_loads == 1 ]] || exit 34
print -r -- READY
'''
    for options in (("-i",), ("-i", "-l"), ("-l",)):
        result = subprocess.run([shutil.which("zsh"), "-d", *options, "-c", probe],
                                cwd=home, env=environment, capture_output=True, text=True, timeout=15)
        assert result.returncode == 0, (options, result)
        assert result.stdout == "READY\n" and result.stderr == "", (options, result)


def main():
    with tempfile.TemporaryDirectory(prefix="dotfiles-zsh-") as temporary:
        temporary = Path(temporary).resolve()
        home = temporary / "home"
        executables = temporary / "bin"
        home.mkdir()
        executables.mkdir()
        for name in ("awk", "basename", "cat", "chmod", "date", "grep", "head", "mkdir",
                     "mktemp", "mv", "pwd", "rm", "rmdir", "sed", "sort", "uname"):
            (executables / name).symlink_to(shutil.which(name))
        for name in ("zshrc", "zshenv", "zlogin", "zlogout"):
            (home / ("." + name)).symlink_to(ROOT / "zsh" / name)
        env = {"HOME": str(home), "ZDOTDIR": str(home), "PATH": str(executables),
               "TERM": "dumb", "LC_ALL": "C", "TMPDIR": str(temporary)}
        remote_home = temporary / "remote-home"
        remote_bin = remote_home / ".local/bin"
        remote_bin.mkdir(parents=True)
        (remote_home / ".zshenv").symlink_to(ROOT / "zsh/zshenv")
        remote_intent = remote_bin / "intent"
        remote_intent.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$*" "$INTENT_APPROVAL_SOCKET"\n')
        remote_intent.chmod(0o755)
        approval_environment = remote_home / ".intent-approval/environment"
        approval_environment.parent.mkdir()
        approval_environment.write_text(
            'export INTENT_APPROVAL_SOCKET="$HOME/.intent-approval/approval.sock"\n')
        remote = subprocess.run(
            [shutil.which("zsh"), "-d", "-c",
             'intent lifecycle inventory --directory "$HOME/.intent-approval"'],
            cwd=remote_home,
            env={**env, "HOME": str(remote_home), "ZDOTDIR": str(remote_home),
                 "PATH": "/usr/bin:/bin", "SSH_CONNECTION": "fixture"},
            capture_output=True, text=True, timeout=15)
        assert remote.returncode == 0, remote.stderr
        assert remote.stdout.splitlines() == [
            f"lifecycle inventory --directory {remote_home}/.intent-approval",
            f"{remote_home}/.intent-approval/approval.sock"], remote
        assert remote.stderr == "", remote
        shell = [shutil.which("zsh"), "-d", "-i", "-l", "-c"]
        probe = '''
[[ -n $PS1 ]] || exit 10
[[ $(bindkey '^R') == *history-incremental-search-backward* ]] || exit 11
(( ! $+functions[nvm] )) || exit 12
for hook in $precmd_functions; do "$hook"; done
print -r -- READY
'''
        early = subprocess.run([*shell, probe], cwd=home, env=env,
                               capture_output=True, text=True, timeout=15)
        assert early.returncode == 0, early.stderr
        assert early.stdout == "READY\n" and early.stderr == "", early
        test_lazy_nvm(temporary, env)
        test_completion_cache(temporary, env)

        # A copied rc can arrive before the rest of the checkout on a new host.
        (home / ".zshrc").unlink()
        shutil.copyfile(ROOT / "zsh/zshrc", home / ".zshrc")
        (home / ".env").write_text('export DOTFILES_LOCAL_SETTING=available\n')
        # A regular ~/.zshrc must never load modules from an unrelated ~/interactive.
        (home / "interactive").mkdir()
        (home / "interactive/prompt.zsh").write_text('print -u2 "unexpected prompt module"\n')
        for checkout in (False, True):
            if checkout:
                (home / ".files").symlink_to(ROOT)
            copied_probe = probe + '[[ $DOTFILES_LOCAL_SETTING == available ]] || exit 30\n'
            if checkout:
                copied_probe += '(( $+functions[recomp] )) || exit 31\n'
            copied = subprocess.run([*shell, copied_probe], cwd=home, env=env,
                                    capture_output=True, text=True, timeout=15)
            assert copied.returncode == 0, (checkout, copied)
            assert copied.stdout == "READY\n" and copied.stderr == "", (checkout, copied)
        (home / ".env").unlink()

        subprocess.run([shutil.which("make"), "zsh-config", f"HOME={home}"],
                       cwd=ROOT, check=True, capture_output=True, text=True)
        # Machine-wide package prefixes are external boundaries. Keep macOS's
        # preinstalled Homebrew tools and other system plugins out of this home.
        profile = home / ".profile"
        isolated = profile.read_text().replace("/opt/", str(temporary / "opt") + "/")
        isolated = isolated.replace("/usr/local/", str(temporary / "usr-local") + "/")
        isolated = isolated.replace("/usr/share/", str(temporary / "usr-share") + "/")
        profile.unlink()
        profile.write_text(isolated)
        # SHELL is intentionally unset; dircolors must select a compatible
        # output format itself when the optional command is available.
        if dircolors := shutil.which("dircolors"):
            (executables / "dircolors").symlink_to(dircolors)
        (home / ".oh-my-zsh").mkdir()  # interrupted framework installation
        partial = subprocess.run([*shell, probe + '''
(( ! $+widgets[fzf-completion] )) || exit 12
(( ! $+functions[zsh_gh_copilot_suggest] )) || exit 13
'''], cwd=home, env=env, capture_output=True, text=True, timeout=15)
        assert partial.returncode == 0, partial.stderr
        assert partial.stdout == "READY\n" and partial.stderr == "", partial
        assert not (home / ".ssh/agent-env").exists()

        # Once fzf and fd become available, startup should activate the widgets
        # rather than suppressing output by disabling all optional integrations.
        fzf = executables / "fzf"
        fzf.write_text(r'''#!/bin/sh
if [ "$*" = --zsh ]; then
    printf '%s\n' 'fzf-completion() { :; }' 'zle -N fzf-completion' 'fzf-cd-widget() { :; }' 'zle -N fzf-cd-widget' '__fzf_defaults() { print -r -- "$1 ${FZF_DEFAULT_OPTS-} $2"; }'
    exit 0
fi
[ -n "${FZF_OPTIONS_CAPTURE-}" ] || exit 1
printf '%s\0' "$FZF_DEFAULT_OPTS" "$@" > "$FZF_OPTIONS_CAPTURE"
exit 130
''')
        fzf.chmod(0o755)
        fd = executables / "fd"
        fd.write_text("#!/bin/sh\nexit 0\n")
        fd.chmod(0o755)
        enabled = subprocess.run([*shell, probe + '''
(( $+widgets[fzf-file-widget-toggle] )) || exit 14
[[ $(bindkey '^G') == *fzf-completion* ]] || exit 15
[[ $(bindkey '^[w') == *zworktree* ]] || exit 16
[[ $(bindkey '^B') == *zzz* ]] || exit 17
TMUX=fixture
source "$HOME/.local/share/zsh/tmux-auto-title.zsh"
mkdir -p "$HOME/selected/next"
_fixture_title=zsh
_fixture_auto=""
tmux() {
    case "$*" in
        *'#{window_index}'*) print 0 ;;
        *'#{pane_active}'*) print 1 ;;
        *'#{window_name}'*) print -r -- "$_fixture_title" ;;
        *'@auto_titled_name') print -r -- "$_fixture_auto" ;;
        rename-window*) _fixture_title="$4" ;;
        set-option*) _fixture_auto="$4" ;;
    esac
}
zle() { :; }
zz() { builtin cd -- "$HOME/selected"; }
_tmux_last_cmd=vim
zzz || exit 18
[[ $_fixture_title == selected ]] || exit 19
_fixture_title=review
zz() { builtin cd -- "$HOME/selected/next"; }
zzz || exit 20
[[ $_fixture_title == review ]] || exit 21
_tmux_last_cmd=vim
zz() { return 130; }
zzz
[[ $? == 130 && $_tmux_last_cmd == vim && $_fixture_title == review ]] || exit 22
'''], cwd=home, env=env, capture_output=True, text=True, timeout=15)
        assert enabled.returncode == 0, enabled.stderr
        assert enabled.stdout == "READY\n" and enabled.stderr == "", enabled
        assert (home / ".zsh/cache/fzf-init.zsh").is_file()
        test_picker_options(env, executables)
        test_transient_prompt(temporary, env, executables)
        print("PASS: noninteractive remote Zsh resolves installed Intent and its approval endpoint; "
              "lazy nvm preserves arguments on first use in interactive and login shells; "
              "completion registration refreshes after 24 hours under ZDOTDIR; "
              "partial zsh setup starts silently; installed fzf activates its widgets; "
              "login/non-login Ctrl-U/Ctrl-O preserve live defaults and the active theme with stale widget colors; "
              "optional preview tools can appear or disappear without retaining inherited widget colors "
              "(controlled fzf boundary); "
              "Ctrl-B updates automatic tmux titles after Vim and preserves manual names and cancellation "
              "(controlled tmux and ZLE boundaries); native Zsh collapses accepted prompts, shows failures, "
              "and refreshes Git status and operation labels without blocking input or showing results "
              "from the previous directory. A burst of commands keeps cached counts and triggers one refresh.")


if __name__ == "__main__":
    main()
