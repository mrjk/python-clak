# Changelog

## Unreleased

### Added

- `clak.runtime.envvars`: env vars are declared once (`declare`, `EnvVar`) and
  resolved with configurable prefixes. `Meta.env_prefixes` (default
  `("CLAK",)`) lets an app read `MYAPP_*`, `CLAK_*` or both, by priority.
  See `documentations/environment.md`.
- `InspectMixin` (alias `ClakInspect`): `--cli-inspect[=env|mixins|tree|runtime|all]`.
- HTTP API as a REST layer (see `documentations/api.md`): method mixins
  (`ApiGetMixin`, `ApiPostMixin`, `ApiPutMixin`, `ApiPatchMixin`,
  `ApiDeleteMixin`), path / query / body parameters (`Argument(api=...)`,
  `Meta.api_params`, `Meta.api_exclude`, `Meta.api_path` templates),
  `Meta.api_expose`, `Meta.api_method`, `Meta.api_prefix`, `Meta.api_status`,
  responses from the command's view with `Accept` / `?format=` negotiation,
  OpenAPI parameters, and `ctx.plugins["api"]` during a request.
- Views: `ClakView.to_data()` / `to_data_view()` export plain data for
  machines; `--format json|yaml`, composite envelopes and the HTTP API use it.
- `ClakUserError(..., status=...)` and `ApiError` set the HTTP status of an
  API error; both are exported from `clak`.

### Changed

- HTTP API (breaking, it was a proof of concept): exposed commands default to
  `GET` (use `ApiPostMixin` for POST), parameters can be in the path or the
  query, and drivers call `api_decode()` then `api_call()`, which returns an
  `ApiResponse`. Clak's own flags (logging, runtime, config paths, ...) are
  declared `api=False` and are not API parameters.
- `ClakContext` now declares `work_dir`, `config`, `interactive` and
  `assume_yes` (default `None`). They are always present in
  `ctx.as_kwargs()`, so every `cli_group(**kwargs)` receives them.
- `clak.comp.logging.get_app_logger` is renamed `configure_logging` (it
  returns nothing); `LOG_SUFFIX_FLAT` / `LOG_SUFFIX_NESTED` name the
  `"==FLAT=="` / `"==NESTED=="` values.
- `TableListFormatter` strips tabs the same way for dicts and lists, also
  with `expand_keys=False`.
- Removed the unused `format_show_payload` / `format_list_payload`.

### Fixed

- `ChoicePrompt` no longer raises `AttributeError` when answered with an
  empty line and a default (it read a `dangerous` flag only `ConfirmPrompt` has).
- `Command(X, help_flags=False)` no longer crashes with `TypeError`: the
  Clak-only `help_flags` kwarg is no longer passed to argparse.
- The internal `__cli_self__` is now a parser default instead of a hidden
  `--__cli_self__` flag, so argv (or an API body) can no longer replace the
  dispatched command and crash dispatch.
- API: request bodies can no longer set internal dests (`__cli_self__`,
  `__cli_cmd__N`, reported as unknown arguments) or `conf_file` (rejected
  like `work_dir`).
- `ctx.runtime.parent_exe` falls back to the parent's argv[0] when
  `/proc/<pid>/exe` is missing or unreadable (e.g. macOS), so `from_shell`
  works there; it used to hold the `/proc` path itself.

## v0.7.0a2 (2026-11-30)

### Fixed

- Ctrl+C (`KeyboardInterrupt`) no longer prints a stack trace: it exits with
  code 130 through `clean_terminate()`; `EOFError` exits cleanly with code 1.
- `CompositeView`: `--line-length` / `view_line_length` now reach the text,
  pprint, markdown and rst sections (documented, but it was dropped).

### Added

- Views: `Dataset` (`clak.views.dataset`) is the validated `(columns, rows)`
  contract (`kind` list/one, `select`, `sort`, `to_payload`); `cli_run` may
  return a cliff-style `(columns, rows)` tuple. Payload errors raise
  `ViewDataError` (a `ValueError`). `ListView.column_scan` (`union` default,
  `first` = legacy first-row columns) is a developer knob.
- Views: formatter registry (`clak.views.formatters`): `ShowView`/`ListView`
  normalize their payload to a `Dataset` and emit it with the `format`
  formatter (`view`/`table`, `json`, `yaml`, `csv`); add more with
  `register_formatter()`. `ListView.column_scan` now applies to every format,
  tables included: ragged rows show all columns (`-` for absent cells).
- Views: `CompositeView` no longer inspects concrete classes. A view
  describes itself with `section_kind`, `tabular`, `section_shared_keys`,
  `section_settings()`, `section_export()` and `section_csv()`, so subclasses
  and custom views work as sections unchanged. Sections are `Section`
  named tuples (still unpackable).
- Views: `ClakView.to_string()` (pure) and `emit()` (print + return) next to
  the historical `render(stdout=...)`; `effective_settings()` is the single
  place where defaults, constructor and call settings are layered.
- View mixins: a concrete mixin names its view (`view = ListView`) and gets
  its CLI options and `Meta.cli_view` from `view.settings_class`; do the same
  with your own `ClakView` subclass.
- Views: the table `--format` choices follow the formatter registry, so a
  formatter added with `register_formatter()` is accepted on the CLI too (even
  when registered after the parser class is defined).
- Views: `strict_settings = True` on a view rejects unknown settings keys
  (`ViewSettingsError`); `settings_extra_keys` lists custom ones. Off by default.
- Views: rendering a non-tabular payload through the lenient legacy fallback
  (e.g. a list of scalars as json) emits a `DeprecationWarning`; return rows,
  a `Dataset` or `(columns, rows)` instead.
- Views: typed settings (`clak.views.settings`, one dataclass per view family)
  validate and normalize settings in `render()`; `settings_default` is derived
  from `ClakView.settings_class` (a hand-written `settings_default` still
  wins), and the CLI `ViewOption`s are built from the same field metadata.
- `Meta.help_color` (`True`/`False`, inherited) toggles colored `--help`.
  `Meta.help_formatter = RecursiveHelpFormatter` keeps working as a legacy
  alias; those classes are now plain markers (no longer argparse
  `HelpFormatter` subclasses) and clak no longer passes `formatter_class` to
  argparse.
- Short `--help`: option groups listed in `Meta.help_collapsed_groups` (default:
  "output options" and the propagated "parent options") are summarized on one
  line. `--help-all` prints everything and `--help-<topic>` (e.g.
  `--help-output`) prints one group. `Argument(help_level="advanced")`
  collapses a single flag; `help_collapsed_groups = []` restores the old
  output, `help_all_flag = None` removes the flag.
- `LongHelpMixin`: `-h` prints the short help and `--help` the full one (inherited
  by subcommands); `--help-all` and `--help-<topic>` are not provided.
- `ApiServerMixin`, `ApiEndpointMixin` and `ApiServeCmd` (POC): serve opted-in
  commands over HTTP (`POST /path/to/cmd`, JSON body), optional basic auth,
  pluggable drivers (FastAPI first, extra `api`).
- Table views (`ShowView`, `ListView`, `CompositeView`) render list/dict
  cells as block YAML by default. If a value can't be dumped (or PyYAML is
  missing), the original value is shown unchanged. This only affects
  `--format view`; yaml/json/csv output is untouched. Opt out with
  `--no-yaml-cells`, `Meta.view_yaml_cells = False`, or `yaml_cells=False`.

### Changed (breaking)

Internal cleanup; most of this is semi-public surface.

| Before | After |
| --- | --- |
| `ParserNode.show_epilog()` | removed (it called a method argparse does not have) |
| `query_cfg_*(report=, override=, raise_on_undeclared=)`, `Node.get_name`, `Fn`, `NullType`/`NotSet`/`UnSetArg`/`UNSET_ARG` | removed; one `NOT_SET` marker |
| `clak.core.nodes.ConfigurationError` / `MissingMetaError` | `clak.exception` |
| `FormatEnv`, `SubParser.meta__help_flags/usage/description/epilog` | removed (`prepare_docstring` wraps `self` itself) |
| `ErrorRenderer`, `ArgumentParser(error_renderer=)`, unused `ArgparseCapabilities` flags | module functions in `clak.core.argp.errors`; flags removed |
| `Terminator` | `clak.core._exception.clean_terminate()` |
| `PluginStore`, `DataStore` | plain `dict` (`ctx.plugins`, `ctx.data`) |
| `clak.core.plugins`, `clak.core` re-exports of internals, most of `clak.runtime` re-exports | `CLI_HOOK_PREFIX` in `clak.core.parser`; import from submodules |
| `LoggingOptMixin.test_logger()` | removed |
| `ctx.facts` built on every dispatch | built on first access; `clak.runtime.facts` is smaller (same API) |
| `clak.comp.help.RichRecursiveHelpFormatter`, `help_document_colorizer` | `clak.core.help_render` |
| `ui_policy`, `ui_session`, `set_ui_settings` in `clak.comp.runtime` | `clak.comp.ui` (still exported from `clak.comp`) |
| column/sort helpers in `clak.views.table` / `table_formatter`; `require_yaml` | `clak.views.columns`; `clak.views.serialize` |
| `ClakView._render()` / `_output()`, per-view `render()` | implement `to_text(payload, settings)`; `render()` is shared |
| `require_rich`, `require_docutils`, `require_rich_for_data`, `_yaml`/`coloredlogs` module sentinels | `clak._optional.require()` / `optional()` |

### Fixed

- `ObjectNamespace` stored a stray `__dict__` key, which leaked into
  `cli_run`/`cli_group` kwargs and `len()`.
- `CompositeView(width="fit")` never shrank equalized tables to the terminal
  (it compared against a mode name that no longer exists).
- The prettytable/ColorTable choice is made at render time, so
  `ClakSettings.set_current()` is honored.

## v0.7.0a1 (2026-11-19)

Alpha of the 0.7 architecture cleanup. Several **breaking changes**; see
"Upgrading" below.

### Upgrading

| Before | After |
| --- | --- |
| `from clak.parser import ...`, `clak.nodes`, `clak.descriptors`, `clak.settings`, `clak.plugins`, `clak.facts`, `clak.log_levels`, `clak.table_formatter`, `clak.argparse_` | `from clak import ...`, or the real module under `clak.core.*`, `clak.runtime.*`, `clak.views.*` |
| `clak.views.rich_style`, `clak.core.argparse_` | `clak.runtime.rich_style`, `clak.core.argp` / `clak.core.help_render` |
| `ArgumentParser`, `SubCommand`, `Cmd`, `ArgumentParserPlus` | `Parser`, `Command` (class: `SubParser`), `clak.core.argp.ArgumentParser` |
| `PluginHelpers.hook_register(...)`, `ctx.cli_methods` | define `cli_hook__<name>(self, instance, ctx, **_)` on a mixin |
| `clak.runtime.CLAK_COLORS` / `CLAK_DEBUG` / `CLAK_LOG_COLORS` | `ClakSettings.current().colors` / `.debug` / `.log_colors`; override with `ClakSettings.set_current(...)` (env var names unchanged) |
| `clak.views.base.merge_view_settings`, `resolve_wrap_budget` | `ClakView.merge_settings`, `resolve_line_length` |
| `Meta.abbrev_commands` defaulted to `False` | defaults to `True`; set `False` to require full command names |

### Changed

- Unique subcommand prefixes are accepted by default (`app s bu` runs
  `app sub buzz`), like long flags already were. Ambiguous prefixes still
  error and exact names always win.
- A subcommand's own `Meta` now overrides settings declared by a mixin on
  an ancestor (e.g. `Meta.view_columns`, `Meta.log_suffix` on a plain
  subcommand under a `ListViewMixin` / `LoggingOptMixin` root), and an
  ancestor's `Meta.view_*` reaches a child that uses the same view mixin.
- `NO_COLOR` also disables auto-colored logs (explicit `--log-colors` /
  `CLAK_LOG_COLORS` still win).
- `--help` width honors `CLAK_COLUMNS`, like `ctx.runtime`.
- UI components without a policy apply the `CI` check of
  `detect_interactive()`.
- View options are declared once in a `ViewOption` registry
  (`clak.comp.views`); mixins list theirs in `_view_options`.
- Dispatch / terminate log under `clak.core._dispatch` /
  `clak.core._exception`.

### Fixed

- Shared class-level `Argument` descriptors were mutated when attached to
  a parser.
- `Parser(False)` passed `False` to `dispatch()` as argv.
- `ctx` / `ctx.args` (`ObjectNamespace`) can be copied and pickled.

### Performance

- `import clak` is about 2x faster (~85 ms instead of ~175-240 ms): rich,
  PyYAML, argcomplete, coloredlogs and `importlib.metadata` are imported on
  first use.
