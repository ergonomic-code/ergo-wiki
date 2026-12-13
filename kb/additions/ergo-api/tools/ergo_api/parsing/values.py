from ..model.values import Literal, NoBody, Value, Wrapped
from .source import Cursor, JSON_SCALAR, Source
from .types import read_type


def read_wrapped(cursor: Cursor) -> Wrapped:
    start = cursor.offset
    cursor.require("{")
    value = read_type(cursor)
    cursor.require("}")
    return Wrapped(value, span=cursor.source.span(start, cursor.offset))


def parse_value(source: Source, context: str, message: str) -> Value:
    cursor = Cursor(source, message)
    if context in {"request", "response"} and cursor.take("none"):
        value = NoBody(span=source.span(0, cursor.offset))
    elif context != "response" and source.text.startswith(('"', "true", "false", "null", "-", *"0123456789")):
        text = cursor.match(JSON_SCALAR)
        value = Literal(text, span=source.span(0, cursor.offset))
    else:
        value = read_type(cursor)
    cursor.end()
    return value
