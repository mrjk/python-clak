"""General runtime flags: attended vs unattended execution.

``RuntimeOptMixin`` adds three flags describing *how the process runs*, not
what it shows, so any mixin or command can read them:

- ``--interactive WHEN``: ``auto`` (default) / ``always`` / ``never``, like
  ``ls --color=WHEN``. ``auto`` means TTY on stdin and stderr, outside CI.
- ``--no-input``: alias of ``--interactive never`` (pip, gcloud, Django).
- ``-y/--yes``: answer confirmations with yes.

Precedence for interactivity: CLI > ``$CLAK_INTERACTIVE`` > ``$CI`` > TTY.
There is deliberately no environment variable for ``--yes``.

Resolved values are published on the context as ``ctx.interactive`` and
``ctx.assume_yes`` (also ``ctx.plugins["runtime"]``), and fed to the generic
UI settings (:func:`clak.comp.ui.set_ui_settings`), which
:func:`clak.comp.ui.ui_session` reads.
"""

import logging
import os
import sys
from typing import IO, Any, Mapping

from clak.common import to_boolean
from clak.comp.ui import set_ui_settings
from clak.core.descriptors import Argument
from clak.exception import ClakUserError
from clak.runtime.envvars import declare, lookup, node_prefixes
from clak.ui import detect_interactive

logger = logging.getLogger(__name__)

ENV_INTERACTIVE = declare(
    "INTERACTIVE",
    "str",
    owner="runtime",
    help="When to prompt: auto, always, never (or a boolean).",
)
INTERACTIVE_ENV = "CLAK_INTERACTIVE"  # default name, for help/docs
INTERACTIVE_CHOICES = ("auto", "always", "never")


def _env_interactive(env: Mapping[str, str], prefixes=None) -> str | None:
    """Parse ``$<PREFIX>_INTERACTIVE`` into auto/always/never, or None."""
    name, raw = lookup(ENV_INTERACTIVE, prefixes, env) or (INTERACTIVE_ENV, "")
    raw = raw.strip().lower()
    if not raw:
        return None
    if raw in INTERACTIVE_CHOICES:
        return raw
    try:
        return "always" if to_boolean(raw) else "never"
    except ValueError:
        logger.warning("Ignoring invalid %s=%r", name, raw)
        return None


def resolve_runtime(
    args: Mapping[str, Any],
    env: Mapping[str, str] | None = None,
    stdin: IO[str] | None = None,
    stderr: IO[str] | None = None,
    prefixes=None,
) -> dict:
    """Resolve runtime flags (pure function, no side effects).

    Args:
        args: parsed CLI values (``interactive``, ``no_input``, ``yes``).
        env: environment (default ``os.environ``).
        stdin: input stream used for TTY detection (default ``sys.stdin``).
        stderr: error stream used for TTY detection (default ``sys.stderr``).
        prefixes: env prefixes (default: process-wide, see ``Meta.env_prefixes``).

    Returns:
        ``{"interactive": bool, "assume_yes": bool, "mode": str, "source": str}``

    Raises:
        ClakUserError: ``--no-input`` combined with ``--interactive`` other than never.
    """
    env = os.environ if env is None else env
    when = args.get("interactive")
    no_input = bool(args.get("no_input"))

    if no_input and when not in (None, "never"):
        raise ClakUserError(
            "--no-input conflicts with --interactive " + str(when),
            advice="Use either --no-input or --interactive=WHEN",
        )

    source = "cli"
    if no_input:
        when = "never"
    elif when is None:
        when, source = _env_interactive(env, prefixes), "env"

    if when in (None, "auto"):
        interactive = detect_interactive(stdin, stderr, env)
        source = "auto" if when is None or source == "cli" else source
        when = "auto"
    else:
        interactive = when == "always"

    return {
        "interactive": interactive,
        "assume_yes": bool(args.get("yes")),
        "mode": when,
        "source": source,
    }


class RuntimeOptMixin:
    """``--interactive``, ``--no-input`` and ``-y/--yes`` flags."""

    yes = Argument(
        "-y",
        "--yes",
        action="store_true",
        default=False,
        help="Answer yes to confirmation prompts",
        api=False,
    )

    interactive = Argument(
        "--interactive",
        metavar="WHEN",
        choices=INTERACTIVE_CHOICES,
        default=None,
        help=(
            "When to prompt: auto (TTY and not CI, default), always, never "
            f"(env: {INTERACTIVE_ENV})"
        ),
        api=False,
    )

    no_input = Argument(
        "--no-input",
        action="store_true",
        default=False,
        help="Never prompt; use defaults or fail (same as --interactive=never)",
        api=False,
    )

    def cli_hook__runtime(self, instance, ctx, **_):
        """Resolve runtime flags and publish them on ctx."""
        hint = "use --interactive=always to allow prompting"
        yes_hint = "pass --yes to confirm"
        if ctx.plugins.get("api"):
            # HTTP API request: never prompt, never assume yes.
            values = {
                "interactive": False,
                "assume_yes": False,
                "mode": "never",
                "source": "api",
            }
            hint = yes_hint = "prompts are not available over the HTTP API"
        else:
            values = resolve_runtime(
                vars(ctx.args),
                stdin=sys.stdin,
                stderr=sys.stderr,
                prefixes=node_prefixes(instance),
            )
        ctx.plugins["runtime"] = values
        ctx.interactive = values["interactive"]
        ctx.assume_yes = values["assume_yes"]
        set_ui_settings(
            ctx,
            interactive=values["interactive"],
            assume_yes=values["assume_yes"],
            hint=hint,
            yes_hint=yes_hint,
        )
        logger.debug("Runtime: %s", values)
