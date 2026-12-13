from dataclasses import dataclass, field
from enum import Enum


@dataclass(frozen=True)
class Position:
    line: int
    column: int


@dataclass(frozen=True)
class Span:
    start: Position
    end: Position


@dataclass(frozen=True)
class Node:
    span: Span = field(kw_only=True, compare=False)


class Form(Enum):
    SINGLE_LINE = "single-line"
    MULTI_LINE = "multi-line"
