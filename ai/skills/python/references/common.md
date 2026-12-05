# Python / uv

Before selecting application tools or an API protocol, read [the installed project policy](../../source-code-lifecycle/SKILL.md). Apply the declared authority and adoption at the configured maturity; preserve external providers’ protocols and established stacks according to that policy.

Follow the verification commands in this skill’s installed entrypoint. Use the installed testing guidance for proportionate evidence and preserve existing repository gates and root configuration.

`uv` replaces pip, virtualenv, poetry, and pyenv. Standard `uv` subcommands work as documented;
this file covers only the defaults to hold to and the traps that have actually cost time.

## Never use pip

| Instead of | Use |
|---|---|
| `pip install X` | `uv add X` |
| `pip install -r requirements.txt` | `uv add -r requirements.txt` to import into a uv project; `uv sync` thereafter |
| `pip freeze > requirements.txt` | `uv lock` (commit `uv.lock`) |
| `python -m venv` + `source .venv/bin/activate` | nothing — `uv run` handles it |
| `python script.py` | `uv run script.py` |
| `pip install black` (global) | `uv tool install black` |

`uv pip ...` exists for legacy compat. Reach for it only when a project genuinely cannot migrate.

## Defaults

- **Never activate a venv.** `uv run <cmd>` syncs and executes in one step; activation drifts.
- **Pin the interpreter**: `uv python pin 3.11` writes `.python-version`. Commit it.
- **Commit `uv.lock`.** In CI use `uv sync --locked` / `uv run --locked` so a stale lockfile fails
  the build instead of being silently rewritten. `--frozen` skips the freshness check; use it only
  when deliberately consuming the existing lockfile without validating project metadata.
- **Dev deps go in a group**: `uv add --dev pytest ruff ty`.

## Python test framework

Choose **pytest** for new Python suites. Declare it in the application's development dependencies and run `uv run --locked pytest` from the project root. The strict profile already uses that command for project tests. Retain an established unittest suite when its runner gives actionable failures and preserves the project's discovery rules.

- **Design the failure a maintainer will read.** Put assertions in collected `test_*` functions or methods. Use direct comparisons such as `assert installed_version == canonical_version` so pytest can show both operands. Add the package and the roles of the two files when the values alone leave the cause ambiguous. If the next step is unclear, include a short inspection command.
- **Assert the caller's promise.** Exercise the candidate through the entrypoint a caller uses. Compare the fields the caller relies on against independently known values. If exact file contents are promised, keep that comparison and use a changed package or line to explain a mismatch. A matching version alone establishes only version agreement.
- **Make each failed case easy to rerun.** Use separate tests for independent claims such as lockfile integrity and runtime compatibility. Use descriptive parameter IDs for repeated cases. A reviewer can rerun one failure with `uv run --locked pytest '<node-id>'`, using the identifier from the CI report.
- **Check the reporter through CI's command.** When adopting the runner or changing its reporting, predict the useful difference, trigger the fault, and rerun the reported pytest node ID against the same inputs. Restore the input and confirm that case passes. A nonzero exit caused by collection or fixture setup leaves the assertion untested. Running a test file directly with Python bypasses pytest's assertion reporting. Start with pytest's built-in assertions and reporter, and add a plugin only for a demonstrated gap.

## One-off scripts: PEP 723 inline metadata

Preferred over `--with` flags because the script stays self-describing and portable:

```python
# /// script
# dependencies = ["requests", "rich"]
# ///
```

Then `uv run script.py`. Use `uv run --with pandas --with matplotlib analyze.py` only for
throwaway invocations where editing the file isn't worth it.

Read [troubleshooting](troubleshooting.md) when investigating uv cache access, Unicode JSON output, or PostgreSQL connection arguments.
