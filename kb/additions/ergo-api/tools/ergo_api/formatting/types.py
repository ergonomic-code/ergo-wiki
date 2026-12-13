from ..model.source import Form
from ..model.types import Collection, Enumeration, Field, Member, Nullable, Object, Primitive, Reference, Sum, Type


def indent(level: int) -> str:
    return "  " * level


def format_members(members: tuple[Member, ...], level: int) -> str:
    lines = [
        member.name + (" |" if index < len(members) - 1 else "")
        for index, member in enumerate(members)
    ]
    return ("\n" + indent(level)).join(lines)


def format_field(field: Field, level: int) -> str:
    return field.name + ("?" if field.optional else "") + ": " + format_type(field.type, level)


def format_object(value: Object, level: int) -> str:
    if value.form == Form.SINGLE_LINE:
        fields = ", ".join(format_field(field, level) for field in value.fields)
        return "{ " + fields + " }" if fields else "{}"
    lines = []
    for index, field in enumerate(value.fields):
        text = indent(level + 1) + format_field(field, level + 1)
        if index < len(value.fields) - 1:
            text += ","
        lines.append(text)
    return "{\n" + "".join(line + "\n" for line in lines) + indent(level) + "}"


def format_type(value: Type, level: int = 0) -> str:
    if isinstance(value, Primitive):
        return value.name + (":" + value.refinement if value.refinement is not None else "")
    if isinstance(value, Reference):
        return "<" + value.name + ">"
    if isinstance(value, Nullable):
        return format_type(value.value, level) + "?"
    if isinstance(value, Collection):
        return "[" + format_type(value.element, level) + "]"
    if isinstance(value, Object):
        return format_object(value, level)
    if isinstance(value, (Enumeration, Sum)):
        prefix = "Enum<" if isinstance(value, Enumeration) else "<"
        if value.form == Form.SINGLE_LINE:
            return prefix + " | ".join(member.name for member in value.members) + ">"
        return prefix + "\n" + indent(level + 1) + format_members(value.members, level + 1) + "\n" + indent(level) + ">"
    raise TypeError(f"Неизвестный тип ErgoApi: {type(value).__name__}")
