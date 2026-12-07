"""Centralized JSON request parsing and field validation helpers."""

import math
from typing import cast

from flask import request
from werkzeug.exceptions import BadRequest, UnsupportedMediaType

from detectiveboard.config import ALLOWED_CARD_COLORS

ALLOWED_PIN_POSITIONS: frozenset[str] = frozenset({"left", "center", "right"})


class InvalidRequestError(ValueError):
    """Raised when a client request payload fails JSON or field validation."""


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
    data: dict[str, object],
    field: str,
    *,
    strip: bool = True,
    lower: bool = False,
    missing_message: str | None = None,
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
    return value


def optional_str(
    data: dict[str, object],
    field: str,
    *,
    default: str | None = None,
    strip: bool = False,
    allow_none: bool = True,
    empty_to_none: bool = False,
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
    data: dict[str, object],
    field: str,
    *,
    default: float,
    allow_str: bool = False,
) -> float:
    """Extract an optional finite float from ``data``, falling back to ``default``."""
    if field not in data or data[field] is None:
        return default
    return parse_finite_float(data[field], field, allow_str=allow_str)


def parse_int(raw: object, field: str) -> int:
    """Validate that ``raw`` is an integer (rejecting booleans)."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise InvalidRequestError(f"{field} must be an integer")
    return raw


def parse_bool(raw: object, field: str) -> bool:
    """Validate that ``raw`` is a boolean."""
    if not isinstance(raw, bool):
        raise InvalidRequestError(f"{field} must be a boolean")
    return raw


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
