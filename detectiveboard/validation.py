"""Centralized JSON request parsing and field validation helpers."""

import math
from collections.abc import Mapping
from typing import cast

from flask import request
from werkzeug.exceptions import BadRequest, UnsupportedMediaType

from detectiveboard.config import (
    ALLOWED_CARD_COLORS,
    ALLOWED_SYMBOL_COLORS,
    ALLOWED_SYMBOL_TYPES,
    SYMBOL_MAX_ROTATION,
    SYMBOL_MIN_ROTATION,
)

ALLOWED_PIN_POSITIONS: frozenset[str] = frozenset({"left", "center", "right"})


class InvalidRequestError(ValueError):
    """Raised when a client request payload fails JSON or field validation."""


class QuotaExceededError(InvalidRequestError):
    """Raised when a user or board exceeds a configured resource quota."""


def json_body(*, allow_empty: bool = False) -> dict[str, object]:
    """Parse and validate that the request body is a JSON object.

    Raises :class:`InvalidRequestError` (handled as HTTP 400 JSON) when the body
    cannot be parsed as JSON or is not a JSON object (e.g. list, string, number,
    boolean, or ``null``).

    When ``allow_empty`` is ``True``, a completely empty request body returns
    ``{}`` instead of raising, while any non-empty malformed or non-object body
    still raises :class:`InvalidRequestError`.
    """
    if allow_empty and not request.get_data():
        return {}
    try:
        payload: object = request.get_json(silent=False)
    except (BadRequest, UnsupportedMediaType) as exc:
        raise InvalidRequestError("Invalid JSON body") from exc
    if not isinstance(payload, dict):
        raise InvalidRequestError("Request body must be a JSON object")
    return cast("dict[str, object]", payload)


def require_str(
    data: Mapping[str, object],
    field: str,
    *,
    strip: bool = True,
    lower: bool = False,
    missing_message: str | None = None,
    max_length: int | None = None,
    too_long_message: str | None = None,
) -> str:
    """Extract a required non-empty string field from ``data``."""
    raw = data.get(field)
    if raw is None:
        raise InvalidRequestError(missing_message or f"{field} is required")
    if not isinstance(raw, str):
        raise InvalidRequestError(f"{field} must be a string")
    value = raw.strip() if strip else raw
    if lower:
        value = value.lower()
    if not value:
        raise InvalidRequestError(missing_message or f"{field} is required")
    if max_length is not None and len(value) > max_length:
        raise InvalidRequestError(
            too_long_message or f"{field} must be at most {max_length} characters"
        )
    return value


def optional_str(
    data: Mapping[str, object],
    field: str,
    *,
    default: str | None = None,
    strip: bool = False,
    allow_none: bool = True,
    empty_to_none: bool = False,
    max_length: int | None = None,
    too_long_message: str | None = None,
) -> str | None:
    """Extract an optional string field from ``data``."""
    if field not in data:
        return default
    raw = data[field]
    if raw is None:
        if not allow_none:
            raise InvalidRequestError(f"{field} must be a string")
        return default
    if not isinstance(raw, str):
        raise InvalidRequestError(f"{field} must be a string")
    value = raw.strip() if strip else raw
    if empty_to_none and not value:
        return None
    if max_length is not None and len(value) > max_length:
        raise InvalidRequestError(
            too_long_message or f"{field} must be at most {max_length} characters"
        )
    return value


def parse_finite_float(
    raw: object,
    field: str,
    *,
    allow_str: bool = False,
) -> float:
    """Validate that ``raw`` is a finite number (rejecting booleans and NaN/Inf)."""
    if isinstance(raw, bool):
        raise InvalidRequestError(f"{field} must be a finite number")
    if isinstance(raw, (int, float)):
        value = float(raw)
    elif allow_str and isinstance(raw, str):
        try:
            value = float(raw)
        except ValueError as exc:
            raise InvalidRequestError(f"{field} must be a finite number") from exc
    else:
        raise InvalidRequestError(f"{field} must be a finite number")
    if not math.isfinite(value):
        raise InvalidRequestError(f"{field} must be a finite number")
    return value


def optional_finite_float(
    data: Mapping[str, object],
    field: str,
    *,
    default: float,
    allow_str: bool = False,
    empty_as_default: bool = False,
) -> float:
    """Extract an optional finite float from ``data``, falling back to ``default``."""
    if field not in data or data[field] is None:
        return default
    raw = data[field]
    if empty_as_default and raw == "":
        return default
    return parse_finite_float(raw, field, allow_str=allow_str)


def parse_int(raw: object, field: str) -> int:
    """Validate that ``raw`` is an integer (rejecting booleans)."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InvalidRequestError(f"{field} must be an integer")
    return raw


def parse_bool(raw: object, field: str, *, allow_str: bool = False) -> bool:
    """Validate that ``raw`` is a boolean (or ``'true'``/``'false'`` if allowed)."""
    if isinstance(raw, bool):
        return raw
    if allow_str and isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
    raise InvalidRequestError(f"{field} must be a boolean")


def validate_card_color(raw: object) -> str | None:
    """Validate a card color value against :data:`ALLOWED_CARD_COLORS`.

    ``None`` and empty string clear the color (returning ``None``). Any other
    non-string or disallowed value raises :class:`InvalidRequestError`.
    """
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or raw not in ALLOWED_CARD_COLORS:
        raise InvalidRequestError("Invalid card color")
    return raw


def validate_pin_position(raw: object) -> str:
    """Validate a card ``pin_position`` value."""
    if not isinstance(raw, str) or raw not in ALLOWED_PIN_POSITIONS:
        raise InvalidRequestError("pin_position must be 'left', 'center', or 'right'")
    return raw


def validate_dimension(
    raw: object,
    field: str,
    *,
    min_value: float,
    max_value: float,
    allow_str: bool = False,
) -> float | None:
    """Validate a card/note dimension (width or height).

    ``None`` resets the dimension to its default CSS size. Any other value must
    be a finite number within ``[min_value, max_value]``.
    """
    if raw is None:
        return None
    value = parse_finite_float(raw, field, allow_str=allow_str)
    if value < min_value or value > max_value:
        raise InvalidRequestError(
            f"{field} must be between {min_value:g} and {max_value:g}"
        )
    return value


def validate_symbol_type(raw: object) -> str:
    """Validate a symbol ``symbol_type`` value against :data:`ALLOWED_SYMBOL_TYPES`."""
    if not isinstance(raw, str):
        raise InvalidRequestError("Invalid symbol type")
    value = raw.strip().lower()
    if not value or value not in ALLOWED_SYMBOL_TYPES:
        raise InvalidRequestError("Invalid symbol type")
    return value


def validate_symbol_color(raw: object) -> str:
    """Validate a symbol ``color`` value against :data:`ALLOWED_SYMBOL_COLORS`."""
    if not isinstance(raw, str):
        raise InvalidRequestError("Invalid symbol color")
    value = raw.strip().lower()
    if not value or value not in ALLOWED_SYMBOL_COLORS:
        raise InvalidRequestError("Invalid symbol color")
    return value


def validate_symbol_rotation(raw: object) -> float:
    """Validate a symbol ``rotation`` angle in degrees."""
    value = parse_finite_float(raw, "rotation")
    if value < SYMBOL_MIN_ROTATION or value > SYMBOL_MAX_ROTATION:
        raise InvalidRequestError(
            f"rotation must be between {SYMBOL_MIN_ROTATION:g} and {SYMBOL_MAX_ROTATION:g}"
        )
    return value
