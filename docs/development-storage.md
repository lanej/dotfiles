# Development storage

`make dev-cache-schedule` installs an hourly user job and the editable `~/.config/dev-cache-budgets.json`. Defaults are 4 GiB for uv, 2 GiB each for Go build, npm download, and Cargo download caches, 4 GiB for Go modules, and 8 GiB across Rust `target` directories in `~/src`, `~/Documents/Codex`, and Paseo worktrees. Run `dev-cache-prune --dry-run` to inspect usage. Setup records the installed Python executable, Node/npm and Go directories, and Go workspace path. Rerun the setup target after replacing Python, Node, or Go or changing the Go workspace. Developer temporary folders are scanned for borrowed cache files; macOS Apple app-private temporary folders are excluded.

The same job budgets 4 GiB for cached Zellij build revisions (`zellij_builds_gib`) and 2 GiB for installed Studio releases (`studio_releases_gib`). Existing budget files inherit both defaults. It removes the oldest eligible revisions first from `${XDG_CACHE_HOME:-~/.cache}/dotfiles/zellij/target` and `${STUDIO_PREFIX:-~/.local}/share/studio/releases`, using the environment of the cleanup job. The newest Zellij build, selected and Pi-registered Studio releases, one additional Studio rollback release, and entries less than 24 hours old can keep a store over its soft budget. Studio registration checks cover the configured Pi agent directory and project settings in the directories scanned for links. The job also retains open or linked artifacts and modified Studio releases. It defers Zellij cleanup during Cargo builds and Studio cleanup while Pi or Studio is running, since Pi can load an extension and close all its files while still needing its release. The launcher targets, shared Bun runtime, and Studio session data are outside the removal scope.

Run `make dev-cache-clean-preview` to preview these two limits and `make dev-cache-clean` to apply them immediately. Both use the installed budget file when present and the repository defaults otherwise.

Preview worktree cleanup across all projects with `stagehand prune ~/src`, or run it from `~/src` without an argument. Inside a repository, the command checks only that repository unless you pass a directory to sweep. Discovery includes grouped projects, stops descending at the first repository in each directory branch, deduplicates linked checkouts, and checks each repository's registered worktrees even when they live outside `~/src`. One table lists repositories, base refs, worktree disk usage, and retention reasons, sorted by disk usage from smallest to largest, with unknown sizes last. A combined estimate follows for eligible checkouts. Terminal progress covers discovery and scanning, including when stdout is redirected. Disk sizes are cached for 15 minutes in `${XDG_CACHE_HOME:-~/.cache}/git-worktree-cleanup`; the `SIZE AGE` column marks cached estimates. Use `--refresh` to remeasure sizes. Missing or replaced directories invalidate their entries. Git state and activity checks run fresh, including immediately before removal. If the cache is unavailable, sizes are measured directly.

Prune only large checkouts with `stagehand prune --min-size 1GiB ~/src`; add `-y` to apply. `--min-size` also works with `--worktree`, `--json`, the acceptance flags, and `--wip-push`. It compares allocated disk usage, retaining checkouts below the threshold and reporting the reason in the table. Filtering always measures eligible checkouts fresh and remeasures before removal, so a cached estimate cannot qualify a checkout that has shrunk. Unknown sizes remain registered. K/M/G/T and KiB/MiB/GiB/TiB use binary units; KB/MB/GB/TB use decimal units. Bare values and B mean bytes, and fractions such as `0.5GiB` are accepted.

Add `-y` to remove eligible worktrees. The tool retains primary, locked, active,
dirty, and unmerged checkouts, plus those with recent HEAD commits, and checks
eligibility again before each removal. Checkout creation time does not set its
age: a new checkout of an old commit can be eligible. Ignored files are retained
except for recognized dependency and build
caches such as `node_modules`, `.venv`, and `target`. It requires `lsof` to
inspect processes belonging to your user; if that check fails, worktrees stay
in place. Each project uses its own `origin/HEAD` ref, falling back to local
`main` or `master`; use `-b` for a different base ref. Refs are read locally,
so refresh them before relying on the report. Project errors are reported
without stopping the remaining sweep, and branches are retained.
Tracked files marked assume-unchanged or skip-worktree retain their checkout,
because Git status can hide edits to those files.

Use explicit exceptions to relax individual eligibility checks. `--accept-dirty` permits discarding tracked edits, untracked files, and edits hidden by assume-unchanged or skip-worktree flags. `--accept-ignored` permits discarding ignored artifacts beyond the usual disposable build caches. `--accept-unmerged` permits removing a checkout whose named local branch retains its unmerged HEAD. `--accept-recent` bypasses the age threshold. Each flag leaves the other checks in place. Preview one dirty checkout with `stagehand prune --accept-dirty --worktree /path/to/checkout`, then apply with `stagehand prune --accept-dirty -y --worktree /path/to/checkout`. Combine flags as needed for one checkout or a project sweep, such as `stagehand prune --accept-unmerged --accept-recent ~/src`.

`--force` is shorthand for all four exceptions. Preview with `stagehand prune --force ~/src` and apply with `stagehand prune --force -y ~/src`. Flags apply to all eligible worktrees in the requested scan; local-file exceptions explicitly report that accepted files will be discarded. The table starts with one preview/apply line. Its `STATUS` column shows the action followed by accepted conditions observed for that checkout, such as `force-remove (dirty,unmerged,recent)`; unused exceptions are omitted. JSON exposes the same `status` and per-row `accepted_conditions` while preserving the machine-readable `action`. `--json` provides structured preview or apply output, and `--integrated` accepts a checkout with the same tree as its base. `--accept-recent` also works with `--wip-push`; the other exceptions and `--force` exclude that preservation mode.

Branches and their commits remain accessible after removal. Detached HEAD still requires the usual merge eligibility. Primary checkouts, Treehouse pool slots, locked or active worktrees, unresolved index conflicts, and unfinished Git operations remain protected. A valid base ref and successful safety checks are still required, and eligibility is rechecked immediately before removal. Unaccepted ignored artifacts and hidden index flags are checked again after the activity check, followed by Git-operation and commit-retention checks.

Preview preservation of dirty or unmerged work with `stagehand prune --wip-push ~/src`. Configure `recovery_allowed_github_owners` in the Worktree Manager settings to enable WIP recovery. Prune accepts GitHub push URLs only for the configured owners and prefers `origin` when eligible. The table shows each proposed recovery branch. Add `-y` to create a unique `wip/cleanup/...` branch, commit tracked changes and untracked source, push that snapshot, verify its remote ref, and remove the checkout. Original branches are retained; detached work gets a named recovery branch too. The age threshold applies before the snapshot commit. A base ref is unnecessary in this mode, and the usual activity, lock, and ignored-artifact checks still apply. Unfinished Git operations are retained. Commit or push failures, remote verification failures, and changes made during publication leave the checkout in place, with any completed WIP commit retained on its local recovery branch.

The Codex `SessionEnd` hook records the ending session for existing Treehouse leases. Stagehand’s separate archive hook schedules targeted `stagehand prune` from confirmed Codex archive state when installed and enabled.

These are periodic size budgets. Go build cache entries are trimmed oldest first,
retaining entries whose mtimes are within the last 25 hours, open, or referenced by an
external symlink. This works while builds and language servers run; protected
entries can keep the cache above its soft budget. Other busy caches and targets
are deferred and checked again on the next run. Native managers clean those caches;
Cargo trims old entries. npm's installed `_npx` tools, installed Rust toolchains,
virtual environments, source, datasets, and browser installations are retained.
Go module cleanup waits until Go processes and language servers stop. Downloaded
Go modules and cached Go toolchain downloads may be fetched again afterward.
Environment or tool symlinks into a cache prevent its eviction.

On macOS, an over-budget Go cache also uses transparent filesystem compression
for verified compiler archives whose mtimes are between 10 minutes and 25 hours old.
Decoded contents and cache keys stay identical; Go reads them normally.
Open, linked, hardlinked, and already-compressed entries are retained.
Compression extends each archive's retention time and reduces allocated storage
without shortening the 25-hour eviction grace period. Savings depend on the
archive contents, so the budget remains a soft target.

Worktrees already share their Git object database. Reuse each package manager's
normal download cache rather than allocating one per task. Keep Python caches
on the same filesystem as virtual environments so uv can use hard links or
copy-on-write clones. Keep distinct dependency versions isolated: symlinking
mutable `node_modules`, virtual environments, or build outputs across different
branches can mix their dependencies or artifacts. Use a package manager's
content store to share immutable package files instead.

Link read-only datasets, verified package artifacts, and browser installations
to their canonical locations when another worktree needs them. Do not copy
these into every checkout. Keep build outputs local and disposable; the Rust
target budget removes inactive outputs when their combined size exceeds its
limit. Test runs needing a temporary cache must remove it at completion.

Include temporary files when sweeping worktrees: preview with `tmp-cleanup` or `tmp-cleanup --dry-run`, then apply with `tmp-cleanup -y`. It scans `/tmp` and, on macOS, the operating system's per-user temp directory. Each candidate and all its descendants must belong to your user and have modification/change times older than seven days; regular files must also have old access times. Use `--age-hours HOURS` to change the grace period, a directory argument to select a subtree inside those temp locations, and `--json` for a machine-readable report. `system-cleanup` applies the purge and its dry run previews it.

The purge retains Git checkouts and bare repositories, entries on another filesystem, sockets/pipes/devices, macOS service temp folders, protected filesystem flags, read-only directories, and entries with open files or process working directories. It traverses and deletes through directory handles without following symlinks, retains entries it cannot inspect, refreshes user process activity before a removal when its sample is more than five seconds old, and rechecks every candidate's contents and identity before removal. Activity checks are snapshots; run cleanup while expected temp-file writers are idle. The report distinguishes proposed removals, confirmed removals, retained entries, and errors, including potentially partial removals.

At task completion, remove the disposable temporary files and directories created by the task, including those created by its subagents, once their useful results are retained in the repository or another durable location. Keep artifacts needed by ongoing work and leave other tasks' files in place. Use a task-specific scratch directory so ownership and cleanup remain clear.
