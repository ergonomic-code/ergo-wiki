from dataclasses import dataclass

from .comments import Comment
from .endpoints import Endpoint
from .rules import Rules
from .source import Node
from .types import Type


@dataclass(frozen=True)
class Model(Node):
    name: str
    type: Type
    rules: Rules | None


@dataclass(frozen=True)
class Document(Node):
    declarations: tuple[Model | Endpoint | Rules, ...]
    comments: tuple[Comment, ...] = ()
