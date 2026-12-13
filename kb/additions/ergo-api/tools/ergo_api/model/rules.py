from dataclasses import dataclass

from .source import Node


@dataclass(frozen=True)
class Rule(Node):
    text: str
    marker: str = "-"


@dataclass(frozen=True)
class Rules(Node):
    items: tuple[Rule, ...]
