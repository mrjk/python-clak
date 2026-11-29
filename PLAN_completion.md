# Completion: static vs dynamic, user-selectable

Status: plan only, nothing implemented.

## Context
Today `clak/comp/completion.py` only prints argcomplete's shell script (`CompCmdRender`, `--completion`). Nothing calls `argcomplete.autocomplete()`, so tab completion does nothing at runtime (roadmap items open). Dynamic completion starts Python on every TAB, which is slow. Goal: support static and dynamic completion, with the end user choosing when both exist.

## Building blocks already in the repo
- The parser tree is real argparse: `ParserNode.children`, `SubParsersAction._name_parser_map`, `choices`/`nargs`/option strings. A static generator can walk it with no argcomplete.
- argcomplete is a core dep, lazily imported. Keep it lazy and only call `autocomplete()` when `_ARGCOMPLETE` is set (import budget ~85 ms).
- Settings conventions: `CLAK_*` env vars, `Meta`/`MetaSetting`, and precedence CLI > env > auto (`resolve_bool_option`).

## Modes
| Mode | At TAB time | Speed | Completes | Weakness |
|---|---|---|---|---|
| static | pure shell function, no Python | ~ms | subcommands, aliases, flags, fixed `choices` | stale after app upgrade (regenerate); no runtime values |
| dynamic | app runs with `_ARGCOMPLETE` set (argcomplete) | 100-400 ms | everything, including per-argument `completer` callables | slow, imports the whole app |
| hybrid (proposed `auto`) | static, except args that declare a completer call back into the app | ms normally, slow only on those args | both | most code |

## Scenarios (inputs: app has dynamic completers? / argcomplete installed? / user preference)
1. No completers, user wants fast: static. Dynamic would add nothing.
2. No completers, user asks dynamic: allowed but it only costs time. Warn once and suggest static.
3. Has completers, user asks static: static script. Dynamic-only args fall back to `choices` or file/no completion. Print a note at generation time.
4. Has completers, user asks dynamic: argcomplete everywhere (slow, complete).
5. Has completers, user leaves `auto`: hybrid. Static for structure, callback only for those args.
6. argcomplete missing, user asks dynamic: `ClakUserError` with the install hint, or `auto` silently falls back to static.
7. Shell support:
   - bash, zsh, fish: static and dynamic.
   - tcsh, powershell: dynamic only (argcomplete). A static request there falls back to dynamic with a warning.
8. Entry point: installed script (`myapp`) works. `python myapp.py` needs `--executable` and the `# PYTHON_ARGCOMPLETE_OK` marker. Static does not need the marker.
9. Staleness: static scripts embed the app version. `myapp completion --check` can warn when it differs. Dynamic never goes stale.
10. Install scope: `eval "$(myapp completion bash)"` (per session), write to the XDG data dir (`XDGDataDirMixin`), or global `activate-global-python-argcomplete` (dynamic only).

## How the user chooses
Resolved at script generation time (the script is what runs later), precedence high to low:
1. CLI: `myapp completion bash --mode static|dynamic|auto`
2. Env: `CLAK_COMPLETION_MODE`
3. App author default: `Meta` setting `completion_mode` (reuses `MetaSetting`)
4. Built-in default: `auto`

Runtime escape hatch in dynamic and hybrid scripts: if `<PROG>_COMPLETE=static` is set, skip the Python callback. Quick fix for someone who finds it slow, without regenerating.

## Implementation steps (when approved)
1. `clak/comp/completion.py`: add `--mode` and a mode resolver. Keep `--shell`, `--executable`, `--no-defaults`.
2. New `clak/comp/static_gen.py`: walk the `ParserNode` tree and emit bash, zsh and fish. Source of truth: option strings, `choices`, subparser map (aliases included).
3. Runtime hook in `Dispatcher.parse_args` (`clak/core/_dispatch.py:31`): `if "_ARGCOMPLETE" in os.environ:` lazy-import argcomplete and call `autocomplete(parser)`.
4. Per-argument `completer`: set it on the action after `attach_arg_to_parser` (`descriptors.py:263`), and add a `completer=` kwarg on `Argument`. This enables hybrid.
5. `Meta` setting `completion_mode`, env `CLAK_COMPLETION_MODE`, optional `completion` extra if argcomplete moves out of core.
6. Docs: update `docs/content/documentations/completion.md` and tick the roadmap items.

## Verification
- Extend `tests/test_completion.py` per mode and per shell (golden output for static bash/zsh/fish).
- Static: drive bash with `COMP_WORDS`/`COMP_CWORD` for subcommands, flags and choices.
- Dynamic: run with `_ARGCOMPLETE=1 COMP_LINE=... COMP_POINT=...`.
- Time static vs dynamic on `examples/`. Check `import clak` stays ~85 ms without `_ARGCOMPLETE`.
- Mode precedence tests (CLI > env > Meta > default) and the missing-argcomplete fallback.
- Run affected tests per edit, the full suite once per phase.

## Open decisions
- Default mode `auto` (hybrid) vs plain `static`.
- Whether tcsh and powershell are worth supporting statically (proposed: dynamic only).
