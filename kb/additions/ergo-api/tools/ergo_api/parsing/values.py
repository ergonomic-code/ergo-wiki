import re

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
    if context in {"request", "response"} and source.text == "none":
        return NoBody(span=source.span())
    if context != "response" and re.fullmatch(JSON_SCALAR, source.text):
        return Literal(source.text, span=source.span())
    cursor = Cursor(source, message)
    value = read_type(cursor)
    cursor.end()
    return value
