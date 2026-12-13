from dataclasses import dataclass, field

from .rules import Rules
from .source import Node
from .types import Type
from .values import Literal, Multipart, NoBody, Value, Wrapped


@dataclass(frozen=True)
class Parameter(Node):
    name: str
    value: Wrapped | Literal


@dataclass(frozen=True)
class HeaderLiteral(Node):
    value: str
    text: str = field(compare=False)


@dataclass(frozen=True)
class Header(Node):
    name: str
    value: Wrapped | HeaderLiteral


@dataclass(frozen=True)
class Request(Node):
    headers: tuple[Header, ...]
    body: Value | Multipart | None


@dataclass(frozen=True)
class Response(Node):
    statuses: tuple[str, ...]
    body: Type | NoBody
    headers: tuple[Header, ...] = ()


@dataclass(frozen=True)
class PathParameter(Node):
    name: str
    type: Type


@dataclass(frozen=True)
class Target(Node):
    origin: str
    segments: tuple[str | PathParameter, ...]


@dataclass(frozen=True)
class Endpoint(Node):
    method: str
    target: Target
    query: tuple[Parameter, ...]
    query_on_separate_lines: bool
    request: Request | None
    responses: tuple[Response, ...]
    rules: Rules | None
    common_response_headers: tuple[Header, ...] = ()
