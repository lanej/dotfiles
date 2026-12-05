# Paseo Tasks

[Paseo Tasks](https://github.com/lanej/paseo-tasks) owns the Pi plugin, deployment guide, and host controls. To include it in [Project Update](project-updates.md), add this to the machine's TOML:

```toml
[project_updates]
paseo = true
```

Run `project-update update paseo` to clone or update `~/src/paseo-tasks`, install the CLI with npm and stage the selected plugin release. Node 24 or newer is required. Set `tools.node = true` to provision it through dotfiles on a machine without Node. `make project-updates` includes Paseo on the same opt-in. A legacy `tools.paseo` value in machine TOML remains accepted, with `project_updates.paseo` taking precedence. The Firstmate mobile compatibility set still retires Firstmate and keeps Pi available.

On an existing deployment, prepare the release from the standalone checkout with `python3 scripts/project-update.py build`, then move the host to that release before updating the dotfiles checkout that supplied the old plugin or Pi extension paths. Follow the [standalone migration guide](https://github.com/lanej/paseo-tasks#prepare-and-enable) to preserve the existing `tasks` plugin ID, daemon home, and task records while repointing the source and Pi configuration. Project Update stages the release and the operator switches the host at an idle boundary.
