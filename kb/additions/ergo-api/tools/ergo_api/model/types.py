from __future__ import annotations

from dataclasses import dataclass

from .source import Form, Node


@dataclass(frozen=True)
class Primitive(Node):
    name: str
    refinement: str | None = None


@dataclass(frozen=True)
class Reference(Node):
    name: str


@dataclass(frozen=True)
class Member(Node):
    name: str


@dataclass(frozen=True)
class Enumeration(Node):
    members: tuple[Member, ...]
    form: Form


@dataclass(frozen=True)
class Sum(Node):
    members: tuple[Member, ...]
    form: Form


@dataclass(frozen=True)
class Collection(Node):
    element: Type


@dataclass(frozen=True)
class Nullable(Node):
    value: Type


@dataclass(frozen=True)
class Field(Node):
    name: str  # JSON spelling, including quotes and escapes.
    type: Type
    optional: bool


@dataclass(frozen=True)
class Object(Node):
    fields: tuple[Field, ...]
    form: Form


Type = Primitive | Reference | Enumeration | Sum | Collection | Nullable | Object
