from ..model.values import Literal, Multipart, NoBody, Value
from .types import format_type, indent


def format_value(value: Value | Multipart, level: int) -> str:
    if isinstance(value, Literal):
        return value.text
    if isinstance(value, NoBody):
        return "none"
    if isinstance(value, Multipart):
        return "multipart/form-data\n" + "\n".join(
            indent(level + 1) + part.name + ": " + format_value(part.value, level + 1)
            for part in value.parts
        )
    return format_type(value, level)
