from dataclasses import dataclass

from .source import Node


@dataclass(frozen=True)
class Comment(Node):
    # Number of preceding tokens, excluding optional separators (, & ?).
    anchor: int
    text: str
    standalone: bool
