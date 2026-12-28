"""Canonical positive decimal quantities, common to every order journal."""
import re
from typing import Final

MAX_QUANTITY_CHARS: Final = 100
_DECIMAL: Final = re.compile(r"(?:[1-9][0-9]*(?:\.[0-9]+)?|0\.[0-9]*[1-9][0-9]*)", re.ASCII)


class PreviewRejected(ValueError):
    """Fixed-message rejection safe to show without echoing the original input."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _positive_quantity(value: object) -> str:
    # Validate canonical decimal grammar before doing any arithmetic.
    # No conversion to float and no rounding, even for long fractional input.
    if type(value) is not str or len(value) > MAX_QUANTITY_CHARS or not _DECIMAL.fullmatch(value):
        raise PreviewRejected("VALIDATION_ERROR", "Quantity must be a positive decimal string.")
    return value.rstrip("0").rstrip(".") if "." in value else value
