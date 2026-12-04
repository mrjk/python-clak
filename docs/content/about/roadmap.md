# Roadmap

What Clak ships today, what is unfinished, and what is planned.
Items here used to live as TODOs scattered in the README and guides.

## Shipped

These are the current **star features** — each has user documentation:

| Feature | Docs |
| --- | --- |
| Class-based CLI on `argparse` (`Parser`, `Argument`, `Command`) | [Features](features.md), [Quickstart](../guides/quickstart.md) |
| Optional `Arg` / `Opt` helpers (positionals vs flags) | [Getting started](../guides/guide_101.md#optional-arg-and-opt-helpers) |
| Nested subcommands + `--help` listing (`top` / `all`) | [Nested guide](../guides/guide_102.md), [Help](../documentations/help.md) |
| Colored `--help` (Rich extra; TTY) | [Colored help](../documentations/help.md) |
| Views (`Show`/`List`/`Pprint`/`Raw`/`Markdown`/`Rst`/`Composite` mixins) | [Views](../documentations/views.md) |
| Logging (`LoggingOptMixin`, `-v` tiers, custom levels) | [Logging](../documentations/logging.md) |
| Error handling (`ClakUserError`, `Meta.known_exceptions`, …) | [Error handling](../documentations/exceptions.md) |
| XDG paths + config file load (`XDGConfFileMixin` + per-flag dir mixins) | [Config](../documentations/config.md) |
| Shell completion script generation (`CompCmdRender`) | [Completion](../documentations/completion.md) |
| Runtime / facts (`ctx.runtime`, `ctx.facts`) | [Runtime](../documentations/runtime.md) |

Optional extras: `mrjk.clak[colors]` (coloredlogs + rich), `mrjk.clak[config]` (PyYAML),
`mrjk.clak[markdown]` (rich), `mrjk.clak[rst]` (docutils), `mrjk.clak[extra]`
(markdown + rst + config), `mrjk.clak[full]` (all).

## Planned

Not implemented yet. Prefer tracking here instead of half-finished guide sections.

### Argparse coverage

- [x] Named help groups via `Argument(..., option_group="Title")` /
  `argument_group="Title"`
  ([argparse groups](https://docs.python.org/3/library/argparse.html#argument-groups))
  (breaking rename from the old `group=` kwarg)
- [x] Exclusive groups via `Argument(..., exclusive_group="key")`
  ([mutual exclusion](https://docs.python.org/3/library/argparse.html#mutual-exclusion))
- [x] Subcommand help sections via `Meta.command_groups` and
  `Command(..., command_group="key")` (formatter metadata; not a second
  `add_subparsers`)
- [x] Subcommand listing depth via `Meta.help_subcommands` (`all` default,
  `top` for immediate children; `Meta.help_hide_parent` defaults True)
- [ ] `--help-all` / `--help-display` / shorter `-h` (end-user flags; listing depth is Meta today)
- [x] Intermixed optional/positional parsing via `Meta.parse_intermixed`
  (default on; set `False` for argparse leftover errors)
  ([intermixed](https://docs.python.org/3/library/argparse.html#intermixed-arguments);
  leaf parsers only; command path stays ordered)
- [x] Unique-prefix subcommands via `Meta.abbrev_commands` (default on;
  ambiguous prefixes error) and long flags via `Meta.abbrev_options`
  (default on, argparse `allow_abbrev`). Unknown commands say
  `unknown command` with a "did you mean" hint
- [x] Ancestor flags copied onto descendants (default on; `propagate=False`
  to keep a flag on that parser). Leaf `--help` group `parent options:`
  (`Meta.propagate_options_group`)
- [ ] Deeper use of argparse extension / plugin hooks

### API helpers

- [x] Distinct `Opt` / `Arg` helpers (optional vs positional). `Argument` remains
  the canonical descriptor and still accepts both; `Arg` / `Opt` are optional
  sugar that reject mixed names. They are not aliases of `Argument`.
- [ ] Automatic mapping of environment variables to CLI options (beyond Clak's own `CLAK_*` / XDG vars);
  building block: `resolve_bool_option` in `clak.common` (CLI > env > auto; used by `resolve_log_colors`)
- [ ] Clearer env-var control of display output (`CLAK_COLUMNS`, `CLAK_COLORS`, `NO_COLOR`, `CLAK_SYNTAX_THEME`)

### Completion

- [ ] Wire runtime `argcomplete.autocomplete()` during parse (shellcode generation already ships)
- [ ] Polish `CompRenderCmdMixin` / `CompRenderOptMixin` UX (executable name defaults, fewer debug leftovers)

### Composition

- [ ] Assemble multiple CLIs from different Python packages into one command tree
- [ ] Invoke another command from `cli_run` (`run_cmd` / command forwarding)
- [ ] Merge an already-built argparse tree into a parent (old inject path;
  rejected as too fragile in
  [ADR 0003](../references/architecture/0003-no-argparse-merging.md); revisit only with
  a maintainable design)

### Packaging / project

- [x] Automated PyPI publish workflow on `v*` tags (`release.yml`; local: `task publish_pypi`)
- [x] Single-source package version at code level (`clak.__version__` via `importlib.metadata`)
- [ ] Portable CI toolkit (mise + shared Taskfile CORE) for reuse across small uv projects

## Deliberately out of scope (for now)

- Replacing `argparse` with another parser backend
- Decorator-first APIs in the style of Click/Typer as the primary surface
  (see [Architecture](../references/architecture/list.md) for design choices)

## Removed aliases

The legacy aliases `ArgumentParser` (use `Parser`), `SubCommand` and `Cmd`
(use `Command`) were removed, along with the `clak.<module>` re-export shims
(`clak.parser`, `clak.nodes`, `clak.settings`, ...). Import from `clak` or
the real modules under `clak.core`, `clak.runtime`, `clak.views`.
`SubParser` remains the class behind `Command`.

`Arg` and `Opt` are optional helpers, not aliases: they subclass `Argument` and
reject mixed positional / flag names.
