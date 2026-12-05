# Beads runtime

Dotfiles does not bundle, install, supervise, or update a Beads service. Install the native tools through Homebrew with `brew install beads dolt`, and use Beads' own commands or an independently configured service manager for their lifecycle. Homebrew installation and `brew services` registration are separate; a launchd job can invoke the Homebrew executable directly.

The [Neovim task explorer](neovim-beads.md) and [task integration](beads-tasks.md) connect to an existing Beads HTTP endpoint. Configure its URL and project UUID explicitly. Neovim also accepts an existing legacy `~/.local/state/beads-service/endpoint.json` record and verifies its identity against the live endpoint; dotfiles no longer creates that record.

Retiring an earlier dotfiles service must preserve its task data. Existing installations may retain their workspace at `~/.local/state/beads-service/workspace` and Dolt data at `~/.local/state/beads-service/dolt`. Stop the old supervisor before starting a replacement against those paths, preserve the configured database and ports, and point the replacement service directly at Homebrew's `beads` and `dolt` executables. Removing the supervisor does not require migrating or deleting the database.
