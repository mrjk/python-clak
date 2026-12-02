"""Text views: Pprint, Raw, Markdown, Rst."""

from __future__ import annotations

from clak._optional import require
from clak.runtime.rich_style import (
    make_rich_console,
    resolve_syntax_theme,
    syntax_kwargs,
)
from clak.runtime.settings import resolve_color_backend, view_colors_enabled
from clak.views.base import (
    TEXT_FORMATS,
    ClakView,
    pformat_truncated,
    resolve_line_length,
    wrap_lines,
)
from clak.views.serialize import check_format
from clak.views.settings import MarkdownSettings, MarkupSettings, TextSettings


def _as_text(payload) -> str:
    """Coerce a payload to text for raw/markdown/rst views."""
    if payload is None:
        return ""
    if isinstance(payload, str):
        return payload
    return str(payload)


def _wrap_text(
    text: str, line_length=None, term_width=None, stdout_tty=None, **_
) -> str:
    """Optionally wrap plain text to the resolved line length."""
    wrap, budget = resolve_line_length(
        line_length=line_length, term_width=term_width, stdout_tty=stdout_tty
    )
    if not wrap or budget is None:
        return text
    return wrap_lines(text, budget)


_FG_MARKDOWN_CLS = None


def _fg_markdown_class(rich_markdown, rich_syntax):
    """Markdown subclass: fenced/indented code is fg-only Syntax, no pane pad."""
    global _FG_MARKDOWN_CLS
    if _FG_MARKDOWN_CLS is not None:
        return _FG_MARKDOWN_CLS

    class FgOnlyCodeBlock(rich_markdown.CodeBlock):
        """Code fence renderer that never paints a theme pane background."""

        def __rich_console__(self, console, options):
            code = str(self.text).rstrip()
            yield rich_syntax.Syntax(
                code,
                self.lexer_name,
                word_wrap=True,
                padding=0,
                **syntax_kwargs(self.theme),
            )

    class FgMarkdown(rich_markdown.Markdown):
        """Markdown with fg-only fenced and indented code blocks."""

        elements = {
            **rich_markdown.Markdown.elements,
            "fence": FgOnlyCodeBlock,
            "code_block": FgOnlyCodeBlock,
        }

    _FG_MARKDOWN_CLS = FgMarkdown
    return FgMarkdown


def render_markdown_text(
    text: str,
    line_length=None,
    term_width=None,
    stdout_tty=None,
    theme=None,
    **_,
):
    """Render markdown source to terminal text via rich (fg-only code)."""
    rich_console = require("rich.console", "Markdown rendering")
    rich_markdown = require("rich.markdown", "Markdown rendering")
    import rich.syntax as rich_syntax

    wrap, budget = resolve_line_length(
        line_length=line_length, term_width=term_width, stdout_tty=stdout_tty
    )
    width = budget if wrap and budget is not None else None
    console = make_rich_console(rich_console, width=width)
    resolved = resolve_syntax_theme(theme)
    markdown_cls = _fg_markdown_class(rich_markdown, rich_syntax)
    with console.capture() as capture:
        console.print(
            markdown_cls(
                text,
                code_theme=resolved,
                inline_code_theme=resolved,
            )
        )
    return capture.get().rstrip("\n")


def render_rst_text(text: str, line_length=None, term_width=None, stdout_tty=None, **_):
    """Render reStructuredText source to plain text via docutils."""
    docutils_core = require("docutils.core", "RST rendering")
    wrap, budget = resolve_line_length(
        line_length=line_length, term_width=term_width, stdout_tty=stdout_tty
    )
    document = docutils_core.publish_doctree(
        source=text,
        settings_overrides={
            "report_level": 5,
            "halt_level": 5,
        },
    )
    plain = _rst_doctree_to_text(document).strip()
    if wrap and budget is not None:
        return wrap_lines(plain, budget)
    return plain


def _rst_doctree_to_text(node) -> str:
    """Walk a docutils doctree into readable plain text."""
    import docutils.nodes as docnodes

    def walk(n, list_prefix=None):
        if isinstance(n, (docnodes.system_message, docnodes.comment)):
            return ""
        if isinstance(n, docnodes.Text):
            return str(n)

        children = getattr(n, "children", [])
        if isinstance(n, (docnodes.title, docnodes.subtitle, docnodes.paragraph)):
            text = "".join(walk(c) for c in children).strip()
        elif isinstance(n, docnodes.literal_block):
            text = "".join(walk(c) for c in children).rstrip()
        elif isinstance(n, docnodes.bullet_list):
            text = "\n".join(walk(child, list_prefix="- ") for child in children)
        elif isinstance(n, docnodes.enumerated_list):
            text = "\n".join(
                walk(child, list_prefix=f"{idx}. ")
                for idx, child in enumerate(children, 1)
            )
        elif isinstance(n, docnodes.list_item):
            body = "\n".join(part for part in (walk(c) for c in children) if part)
            prefix = list_prefix or "- "
            lines = body.split("\n") if body else [""]
            out = [prefix + lines[0]]
            indent = " " * len(prefix)
            out.extend(f"{indent}{line}" if line else line for line in lines[1:])
            text = "\n".join(out)
        elif isinstance(n, (docnodes.document, docnodes.section, docnodes.block_quote)):
            parts = [walk(c) for c in children]
            text = "\n\n".join(part for part in parts if part)
        else:
            parts = [walk(c) for c in children]
            text = "".join(part for part in parts if part)
        return text

    return walk(node)


class _TextSectionMixin:
    """Composite protocol of text views: they also take ``line_length``."""

    section_shared_keys = ClakView.section_shared_keys | {"line_length"}


class PprintView(_TextSectionMixin, ClakView):
    "Render any payload with pprint"

    section_kind = "pprint"

    settings_class = TextSettings

    def to_text(self, payload, settings):
        return pformat_truncated(payload, **settings)


class RawView(_TextSectionMixin, ClakView):
    "Render payload as plain text"

    section_kind = "raw"

    settings_class = TextSettings

    def to_text(self, payload, settings):
        return _wrap_text(_as_text(payload), **settings)

    def to_data(self, payload, settings):  # noqa: ARG002 - view protocol
        return _as_text(payload)


class _MarkupView(_TextSectionMixin, ClakView):
    """Markup source rendered for the terminal, or raw with ``format=raw``."""

    settings_class = MarkupSettings
    api_formats = ClakView.api_formats | {"raw"}

    def to_data(self, payload, settings):  # noqa: ARG002 - view protocol
        return _as_text(payload)

    def to_text(self, payload, settings):
        text = _as_text(payload)
        fmt = settings.pop("format", None) or "view"
        check_format(fmt, TEXT_FORMATS)
        if fmt == "raw":
            return _wrap_text(text, **settings)
        return self.render_markup(text, settings)

    def render_markup(self, text: str, settings: dict) -> str:
        """Render markup *text* for the terminal."""
        raise NotImplementedError


class MarkdownView(_MarkupView):
    "Render markdown text (or raw source with format=raw)"

    settings_class = MarkdownSettings
    section_kind = "markdown"
    instance_settings = ("theme",)

    def render_markup(self, text, settings):
        if resolve_color_backend() == "none" or not view_colors_enabled(
            stdout_tty=settings.get("stdout_tty"),
            clak_colors=settings.get("clak_colors"),
        ):
            return _wrap_text(text, **settings)
        return render_markdown_text(text, **settings)


class RstView(_MarkupView):
    "Render reStructuredText (or raw source with format=raw)"

    section_kind = "rst"

    def render_markup(self, text, settings):
        return render_rst_text(text, **settings)
