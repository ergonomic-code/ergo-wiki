import json

from ..model.source import Form
from ..model.types import Collection, Enumeration, Field, Member, Nullable, Object, Primitive, Reference, Sum, Type
from .source import Cursor, JSON_STRING, NAME, Source


PRIMITIVES = frozenset({"String", "Number", "Boolean", "Binary", "Object"})
RESERVED_MODEL_NAMES = PRIMITIVES | {"Enum", "true", "false", "null", "none"}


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
        if len(members) == 1:
            cursor.source.fail(f"ссылку на модель {members[0].name} записывают без угловых скобок", start)
        value = Sum(members, form(cursor.source, start, cursor.offset), span=cursor.source.span(start, cursor.offset))
    else:
        value = read_named_type(cursor)
    cursor.spaces()
    if cursor.take("?"):
        value = Nullable(value, span=cursor.source.span(start, cursor.offset))
    cursor.spaces()
    return value


def read_named_type(cursor: Cursor) -> Primitive | Reference | Enumeration:
    start = cursor.offset
    name = cursor.match(NAME)
    if name not in RESERVED_MODEL_NAMES:
        return Reference(name, span=cursor.source.span(start, cursor.offset))
    if name == "Enum":
        cursor.spaces()
        cursor.require("<")
        members = read_members(cursor)
        return Enumeration(members, form(cursor.source, start, cursor.offset), span=cursor.source.span(start, cursor.offset))
    if name not in PRIMITIVES:
        cursor.source.fail(cursor.message, start)
    cursor.spaces()
    refinement = None
    if cursor.take(":"):
        cursor.spaces()
        refinement = cursor.match(NAME)
    return Primitive(name, refinement, span=cursor.source.span(start, cursor.offset))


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
