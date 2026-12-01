# Environment variables

Every environment variable clak reads is declared once, in code, with
`clak.runtime.envvars.declare()`. Core and components share the same
resolution logic and the same listing (`--cli-inspect=env`).

## Prefixes

Each variable has an unprefixed name (`LOG_COLORS`). The real names come from
`Meta.env_prefixes`, an ordered tuple: the first prefix that is set wins.

```python
class App(LoggingOptMixin, Parser):
    class Meta:
        env_prefixes = ("MYAPP", "CLAK")   # MYAPP_LOG_COLORS, then CLAK_LOG_COLORS
```

| `env_prefixes` | Variables read |
| --- | --- |
| *(unset)* | `CLAK_*` only (default) |
| `("MYAPP", "CLAK")` | `MYAPP_*`, then `CLAK_*` |
| `("MYAPP",)` | `MYAPP_*` only; `CLAK_*` is ignored |

Standard variables (`NO_COLOR`, `PAGER`, ...) are never prefixed.

The root node's `Meta.env_prefixes` also becomes the process-wide default used
by code with no node at hand (`ClakSettings.from_env()`, terminal size, pager,
facts timeout). `Meta.log_colors_env` still works as an explicit override for
`--log-colors` and wins over the prefixes.

Precedence, unchanged: CLI flag > environment > `Meta` > built-in default.

## Declaring variables in a component

```python
from clak.runtime.envvars import declare, get, node_prefixes

ENV_RETRIES = declare("RETRIES", "int", default=3, owner="myapp", help="Retry count.")

def cli_hook__retries(self, instance, ctx, **_):
    retries = get(ENV_RETRIES, node_prefixes(instance))
```

Types: `str`, `bool`, `int`, `float`, `choice` (with `choices=(...)`). Use
`resolve()` to also learn which variable supplied the value, and pass
`env={...}` in tests instead of monkeypatching.

## Inspecting

Add `InspectMixin` (alias `ClakInspect`) to any node:

```console
$ myapp --cli-inspect=env      # env vars, names read, values, sources
$ myapp --cli-inspect=mixins   # MRO: flags, commands, hooks, Meta settings
$ myapp --cli-inspect=tree     # command tree
$ myapp --cli-inspect=runtime  # ctx.runtime, ctx.settings, ctx.plugins
$ myapp --cli-inspect          # all of the above
```

Output is YAML (JSON when PyYAML is missing). Only variables declared by
imported modules are listed.

## Reference

`<P>` stands for each prefix of `Meta.env_prefixes` (default `CLAK`).

| Variable | Type | Default | Owner | Purpose |
| --- | --- | --- | --- | --- |
| `<P>_COLORS` | bool | `True` | core | Global color kill switch. |
| `<P>_COLOR_BACKEND` | str | `auto` | core | Color backend: none, rich or auto. |
| `<P>_DEBUG` | bool | `False` | core | Enable DEBUG logging and tracebacks. |
| `NO_COLOR` | str | - | core | Disable colors when non-empty ([no-color.org](https://no-color.org)). |
| `<P>_LOG_COLORS` | bool | - | logging | Default for `--log-colors`. |
| `<P>_COLUMNS` | int | - | runtime | Terminal width override. |
| `<P>_LINES` | int | - | runtime | Terminal height override. |
| `<P>_FACTS_TIMEOUT` | float | `30` | runtime | Seconds for blocking `ctx.facts` lookups; 0 skip, -1 none. |
| `<P>_INTERACTIVE` | str | - | runtime | When to prompt: auto, always, never (or a boolean). |
| `<P>_NARROW_WIDTH` | int | - | runtime | Column count below which help is narrow. |
| `<P>_PAGER` | str | - | runtime | Pager command (then `PAGER`). |
| `<P>_SYNTAX_THEME` | str | `ansi_dark` | views | Pygments/Rich Syntax theme. |

Also read as-is, unprefixed: `PAGER`, `CI`, `NO_COLOR`, `FORCE_COLOR`,
`CLICOLOR_FORCE`, `TERM`, `COLORTERM`, `XDG_*_HOME`.
