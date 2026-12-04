"""Parse service fields using the same bounds for commands and stored facts."""
from datetime import date
from math import isfinite
import re
import unicodedata

from runtime.errors import BusinessError


def code(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z][A-Z0-9-]{2,38}", value):
        raise BusinessError(f"{label} must be a physical identifier", 400)
    return value


def phrase(value, label, limit=95):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise BusinessError(f"Invalid {label}", 400)
    return " ".join(value.split())


def day(value):
    try:
        result = date.fromisoformat(value)
    except (ValueError, TypeError) as error:
        raise BusinessError("Expected a date in YYYY-MM-DD", 400) from error
    if result.isoformat() != value:
        raise BusinessError("Expected a date in YYYY-MM-DD", 400)
    return value


def measure(value, label, minimum=0.0, maximum=8000.0):
    if type(value) not in (int, float) or not minimum <= value <= maximum or not isfinite(value):
        raise BusinessError(f"{label} outside measurable bounds", 400)
    return float(value)


def number(value, label, low, high):
    if type(value) is not int or not low <= value <= high:
        raise BusinessError(f"{label} outside supported range", 400)
    return value


def flag(value, label):
    if not isinstance(value, bool):
        raise BusinessError(f"{label} must be Boolean", 400)
    return value


def terms(value):
    base = unicodedata.normalize("NFKC", value).casefold()
    return tuple(dict.fromkeys(re.findall(r"[^\W_]+", base)))


def vocabulary(value, label):
    if not isinstance(value, list) or not 1 <= len(value) <= 12:
        raise BusinessError(f"{label} requires 1–12 entries", 400)
    result = set()
    for item in value:
        text = phrase(item, label, 35)
        parsed = terms(text)
        if len(parsed) != 1:
            raise BusinessError(f"{label} entries must be single terms", 400)
        if parsed[0] in result:
            raise BusinessError(f"Duplicate {label} entry", 400)
        result.add(parsed[0])
    return tuple(sorted(result))


def one(cursor, name):
    row = cursor.fetchone()
    if row is None:
        raise BusinessError(f"Unknown {name}", 404)
    return row
