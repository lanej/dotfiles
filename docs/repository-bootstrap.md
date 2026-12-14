# Source Code

[Source Code](https://github.com/lanej/source-code) provides the project setup CLI, canonical skills, and language profiles. The dotfiles `workstation` set registers it as a stateless project at `~/src/source-code`. Override its checkout path under `[projects.source-code]` in the machine configuration if needed.

```sh
project-update update source-code
source-code skill --topic setup
```

Project Update creates or updates the checkout, links `source-code` and `repo-bootstrap` into `~/.local/bin`, and verifies the links. The first clone requires Git access to the private repository. `make install` also provisions the checkout when the tool is selected. `make source-code-config` configures an existing checkout and registers the dotfiles Git worktree hook. `repo-bootstrap` continues to invoke `source-code setup`.

## Move existing linked projects

Projects with copied skills carry their own packages. For linked projects that point into dotfiles, use the previous dotfiles CLI to preview and apply `setup --skill-storage copied` before updating dotfiles. Then use the standalone CLI to preview and apply `setup --skill-storage linked`. Supply the project's existing authority and adoption to both commands. Run `source-code validate --strict` and check that its canonical path is the standalone checkout.

Dotfiles retains the old package paths during the transition so existing linked guidance remains readable. Use the standalone repository for updates to the installer, language profiles, and project skills.

See the [Source Code setup and upgrade guide](https://github.com/lanej/source-code/blob/main/docs/repository-bootstrap.md) for the CLI contract and profile options.
