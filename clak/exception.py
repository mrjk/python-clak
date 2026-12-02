"Exception classes"


class ClakError(Exception):
    """Base clak error.

    ``status`` is the HTTP status the API answers with (``None``: the API
    picks one, 400 for user errors).
    """

    rc = 99
    advice = None
    message = None
    status = None

    def __init__(self, message=None, advice=None, status=None):
        self.message = message
        self.advice = advice
        if status is not None:
            self.status = status
        super().__init__(message)


# User errors
# ==============================


class ClakUserError(ClakError):
    "User error"

    rc = 1
    advice = None


class ClakParseError(ClakUserError):
    "Raised when there is a parse issue"

    rc = 2

    def __init__(self, message=None, advice=None, parser=None, status=None):
        self.parser = parser
        super().__init__(message, advice, status=status)


class ClakExitError(ClakUserError):
    "Raised when there is a exit"

    rc = 4


class ApiError(ClakUserError):
    """Answer an HTTP API request with *status* (a user error on the CLI)."""

    def __init__(self, status: int, message: str, advice=None):
        super().__init__(message, advice, status=status)


# Application errors
# ==============================
class ClakAppError(ClakError):
    "Application error"

    rc = 30


class ClakNotImplementedError(ClakAppError):
    "Raised when a method is not implemented"

    rc = 31


class ClakBugError(ClakAppError):
    "Raised when a bug is found"

    rc = 32


# Developer errors (Meta configuration)
# ==============================
class ConfigurationError(Exception):
    """Raised when a configuration setting cannot be found."""


class MissingMetaError(ConfigurationError):
    """Raised when a meta setting is not declared before being used."""
