from dataclasses import dataclass

from .source import Node
from .types import Type


@dataclass(frozen=True)
class Literal(Node):
    text: str


@dataclass(frozen=True)
class Wrapped(Node):
    value: Type


@dataclass(frozen=True)
class NoBody(Node):
    pass


Value = Type | Literal | NoBody


@dataclass(frozen=True)
class Part(Node):
    name: str
    value: Value


@dataclass(frozen=True)
class Multipart(Node):
    parts: tuple[Part, ...]
