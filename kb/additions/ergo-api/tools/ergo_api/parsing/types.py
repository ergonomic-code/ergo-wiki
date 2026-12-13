import json

from ..model.source import Form
from ..model.types import Collection, Enumeration, Field, Member, Nullable, Object, Primitive, Reference, Sum, Type
from .source import Cursor, JSON_STRING, NAME, Source


PRIMITIVES = frozenset({"String", "Number", "Boolean", "Binary", "Object"})


def form(source: Source, start: int, end: int) -> Form:
    return Form.MULTI_LINE if "\n" in source.text[start:end] else Form.SINGLE_LINE


def read_type(cursor: Cursor) -> Type:
    cursor.spaces()
    start = cursor.offset
    if cursor.take("["):
        element = read_type(cursor)
        cursor.require("]")
        value = Collection(element, span=cursor.source.span(start, cursor.offset))
    elif cursor.source.text.startswith("{", start):
        value = read_object(cursor)
    elif cursor.take("<"):
        members = read_members(cursor)
        span = cursor.source.span(start, cursor.offset)
        style = form(cursor.source, start, cursor.offset)
        if len(members) == 1:
            if style == Form.MULTI_LINE:
                cursor.source.fail("ссылка на модель записывается на одной строке", start)
            value = Reference(members[0].name, span=span)
        else:
            value = Sum(members, style, span=span)
    elif cursor.take("Enum"):
        cursor.spaces()
        cursor.require("<")
        members = read_members(cursor)
        value = Enumeration(members, form(cursor.source, start, cursor.offset), span=cursor.source.span(start, cursor.offset))
    else:
        name = cursor.match(NAME)
        if name not in PRIMITIVES:
            cursor.fail()
        cursor.spaces()
        refinement = None
        if cursor.take(":"):
            cursor.spaces()
            refinement = cursor.match(NAME)
        value = Primitive(name, refinement, span=cursor.source.span(start, cursor.offset))
    cursor.spaces()
    if cursor.take("?"):
        value = Nullable(value, span=cursor.source.span(start, cursor.offset))
    cursor.spaces()
    return value


def read_members(cursor: Cursor) -> tuple[Member, ...]:
    members = []
    names = set()
    while True:
        cursor.layout()
        start = cursor.offset
        name = cursor.match(NAME)
        if name in names:
            cursor.source.fail(f"повтор варианта {name}", start)
        names.add(name)
        members.append(Member(name, span=cursor.source.span(start, cursor.offset)))
        separator = cursor.offset
        cursor.layout()
        if cursor.take(">"):
            return tuple(members)
        if not cursor.take("|"):
            cursor.source.fail("знак | ставится между элементами перечисления или типа-суммы", separator)


def read_object(cursor: Cursor) -> Object:
    start = cursor.offset
    cursor.require("{")
    cursor.layout()
    fields = []
    names = set()
    while not cursor.take("}"):
        if cursor.offset == len(cursor.source.text):
            cursor.source.fail(f"{cursor.message}: объект должен заканчиваться на }}", cursor.offset)
        field_start = cursor.offset
        name = cursor.match(JSON_STRING)
        if name == '""':
            cursor.fail()
        key = json.loads(name)
        if key in names:
            cursor.source.fail(f"повтор имени поля {name}", field_start)
        names.add(key)
        cursor.spaces()
        optional = cursor.take("?")
        cursor.spaces()
        cursor.require(":")
        cursor.spaces()
        value = read_type(cursor)
        field_end = cursor.offset
        cursor.layout()
        comma = cursor.take(",")
        if comma:
            field_end = cursor.offset
            cursor.layout()
        fields.append(Field(name, value, optional, span=cursor.source.span(field_start, field_end)))
        if not comma and not cursor.source.text.startswith("}", cursor.offset):
            cursor.fail()
    return Object(tuple(fields), form(cursor.source, start, cursor.offset), span=cursor.source.span(start, cursor.offset))
