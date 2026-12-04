"""Common utility functions for text processing and string manipulation.

This module provides helper functions for working with text, particularly
around handling docstring indentation and formatting.
"""

import inspect
import os

# Key of the UI settings in ``Context.plugins``.
UI_SETTINGS_KEY = "ui_settings"


class Sentinel:
    """Falsy named placeholder for "no value" (``None`` stays a valid value)."""

    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __repr__(self):
        return self.name

    __str__ = __repr__

    def __bool__(self):
        return False

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


UNSET = Sentinel("UNSET")


def replace_tabs(text, value=None):
    """Replace all tabs with spaces in a text string.

    Args:
        text (str): The text to process
        spaces (int): Number of spaces to replace each tab with. Defaults to 2.

    Returns:
        str: The text with tabs replaced by spaces
    """
    if not isinstance(text, str):
        return text
    value = value if isinstance(value, str) else "  "
    return text.replace("\t", value)


class CleandocProxy:
    """Proxy so ``{self.__doc__}`` is stable across Python versions.

    Python 3.13+ stores already-dedented docstrings on objects; older
    versions keep source indentation. Always expose ``inspect.cleandoc`` text.
    """

    __slots__ = ("_obj",)

    def __init__(self, obj):
        object.__setattr__(self, "_obj", obj)

    @property
    def __doc__(self):
        doc = self._obj.__doc__
        return inspect.cleandoc(doc) if isinstance(doc, str) else doc

    def __getattr__(self, name):
        return getattr(self._obj, name)


def deindent_docstring(text, reindent=False):
    """
    Remove indentation from a docstring.

    If the first line is empty and the second line starts with whitespace,
    extracts that whitespace as the indentation level and removes it from all lines.

    Args:
        text (str): The docstring text to process
        reindent (str|bool): If a string is provided, reindents all lines with that string.
                            If False, no reindentation is performed.

    Returns:
        str: The deindented (and optionally reindented) docstring
    """
    # If first line is empty, and second line starts with a space or tab,
    # then extract the second line indent, and remove it from all lines
    out = text
    lines = text.split("\n")
    if len(lines) > 1 and lines[0] == "":
        indent = lines[1][: len(lines[1]) - len(lines[1].lstrip())]
        out = "\n".join(
            [line[len(indent) :] if line.startswith(indent) else line for line in lines]
        )

    if isinstance(reindent, str) and reindent:
        # Reindent all lines
        out = "\n".join(
            [reindent + line if line.strip() else line for line in out.split("\n")]
        )

    return out


def to_boolean(value):
    "Convert anything to boolean value"

    if isinstance(value, bool):
        return value

    value = str(value).lower()

    default_values = {
        "1": True,
        "true": True,
        "yes": True,
        "y": True,
        "on": True,
        "t": True,
        "0": False,
        "false": False,
        "no": False,
        "n": False,
        "off": False,
        "f": False,
    }

    try:
        return default_values[value]
    except KeyError:
        raise ValueError(f"Invalid boolean value: {value}") from None


def env_bool(name, default=None, env=None):
    """Boolean value of environment variable *name*, or *default* when unset."""
    raw = (os.environ if env is None else env).get(name)
    return default if raw is None else to_boolean(raw)


def resolve_bool_option(cli_value=None, env_value=None, auto=False):
    """Resolve optional boolean: explicit CLI, then env, then auto.

    ``cli_value`` / ``env_value`` of ``None`` means unset.
    ``auto`` may be a bool or a zero-arg callable returning a bool.
    """
    if cli_value is not None:
        return bool(cli_value)
    if env_value is not None:
        return bool(env_value)
    if callable(auto):
        return bool(auto())
    return bool(auto)


class ObjectNamespace:
    """A simple attribute-based namespace."""

    # see also: https://dev.to/taqkarim/extending-simplenamespace-for-nested-dictionaries-58e8

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def __repr__(self):
        keys = sorted(k for k in self.__dict__ if not k.startswith("_"))
        return f"{type(self).__name__}[{', '.join(keys)}]"

    def get(self, key, default=None):
        "Return the value for key if key is in the dictionary, else default."
        return self.__dict__.get(key, default)

    def update(self, **kwargs):
        "Update the dictionary with the key-value pairs from kwargs."
        self.__dict__.update(kwargs)

    def __getattr__(self, key):
        # Missing plain names read as None (CLI dests may be absent), but
        # dunder lookups must fail normally so copy/pickle/inspect work.
        if key.startswith("__") and key.endswith("__"):
            raise AttributeError(key)
        return self.__dict__.get(key, None)

    def __setattr__(self, key, value):
        self.__dict__[key] = value

    def __iter__(self):
        return iter(self.__dict__)

    def __len__(self):
        return len(self.__dict__)
