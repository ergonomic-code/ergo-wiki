from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NoReturn

from ..diagnostics import Diagnostic, ParseError
from ..model.source import Position, Span


NAME = r"[A-Za-z_][A-Za-z0-9_.-]*"
STATUS = re.compile(r"(?P<codes>[1-5][0-9]{2}(?:[ \t]*,[ \t]*[1-5][0-9]{2})*)(?:[ \t]+|$)")
RULE_MARKER = re.compile(r"(?P<marker>-|[0-9]{1,9}[.)]) ")
QUOTED_TEXT = r'"(?:\\.|[^"\\\n])*"'
BACKTICK_TEXT = r'`(?:\\[\\`]|[^`\\\r\n])*`'
JSON_STRING = r'"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"'
JSON_SCALAR = rf'(?:{JSON_STRING}|true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)'


@dataclass(frozen=True)
class Source:
    text: str
    line: int = 1
    column: int = 1

    def position(self, offset: int) -> Position:
        prefix = self.text[:offset]
        breaks = prefix.count("\n")
        column = len(prefix.rsplit("\n", 1)[-1]) + 1 if breaks else self.column + offset
        return Position(self.line + breaks, column)

    def span(self, start: int = 0, end: int | None = None) -> Span:
        return Span(self.position(start), self.position(len(self.text) if end is None else end))

    def slice(self, start: int, end: int | None = None) -> Source:
        position = self.position(start)
        return Source(self.text[start:end], position.line, position.column)

    def fail(self, message: str, offset: int = 0) -> NoReturn:
        raise ParseError((Diagnostic(self.position(offset), message),))


def normalize_line_endings(text: str) -> str:
    text = text.replace("\r\n", "\n")
    if (offset := text.find("\r")) != -1:
        Source(text).fail("одиночный CR недопустим: используйте LF или CRLF", offset)
    return text


def source_lines(text: str) -> tuple[Source, ...]:
    lines = []
    for number, line in enumerate(text.split("\n"), start=1):
        content = line.strip(" \t")
        if content:
            # Keep the separator of an empty rule marker for the rule parser.
            if (prefix := RULE_MARKER.match(line)) and content == prefix["marker"]:
                content = prefix[0]
            lines.append(Source(content, number, len(line) - len(line.lstrip(" \t")) + 1))
    return tuple(lines)


def combine(lines: tuple[Source, ...]) -> Source:
    text = lines[0].text
    previous_end = lines[0].span().end.line
    previous_column = lines[0].span().end.column
    for line in lines[1:]:
        if line.line == previous_end:
            text += " " * (line.column - previous_column) + line.text
        else:
            text += "\n" * (line.line - previous_end) + " " * (line.column - 1) + line.text
        previous_end = line.span().end.line
        previous_column = line.span().end.column
    return Source(text, lines[0].line, lines[0].column)


def split_at(lines: tuple[Source, ...], marker: str) -> tuple[tuple[Source, ...], tuple[Source, ...]]:
    index = next((index for index, line in enumerate(lines) if matches_heading(line.text, marker)), len(lines))
    return lines[:index], lines[index:]


def matches_heading(text: str, heading: str) -> bool:
    if heading.endswith(" Rules:"):
        pattern = r"[ \t]+".join(map(re.escape, heading.split()))
        return re.match(pattern, text) is not None
    return text == heading


def open_delimiters(text: str) -> tuple[str, ...]:
    pending = []
    literal_end = 0
    for match in re.finditer(rf'{QUOTED_TEXT}|{NAME}=|[{{}}<>]', text):
        if match.start() < literal_end:
            continue
        token = match[0]
        if token.endswith("=") and not pending:
            literal = re.match(r"[^\s&{}#]+", text[match.end():])
            if literal is not None:
                literal_end = match.end() + literal.end()
        if token == "{":
            pending.append("}")
        elif token == "<":
            pending.append(">")
        elif pending and token == pending[-1]:
            pending.pop()
    return tuple(pending)


def join_types(lines: tuple[Source, ...], *, first_offset: int = 0) -> tuple[Source, ...]:
    joined = []
    literal_headers = False
    start = 0
    while start < len(lines):
        line = lines[start]
        if line.text == "Headers:":
            literal_headers = True
        elif line.text in {"Body:", ">", "<"} or STATUS.match(line.text):
            literal_headers = False
        literal = literal_headers and re.fullmatch(rf"{NAME}[ \t]*:[ \t]*[^\s{{].*", line.text)
        offset = first_offset if start == 0 else 0
        end = start + 1
        response_marker = line.text == "<" and (end == len(lines) or not re.match(NAME, lines[end].text))
        pending = () if literal or response_marker else open_delimiters(line.text[offset:])
        while pending and end < len(lines):
            if lines[end].text in {"Headers:", "Body:"} or (lines[end].text == ">" and pending[-1] != ">"):
                break
            end += 1
            pending = open_delimiters(combine(lines[start:end]).text[offset:])
        joined.append(combine(lines[start:end]))
        start = end
    return tuple(joined)


class Cursor:
    """Mutable cursor confined to a single parsing calculation."""

    def __init__(self, source: Source, message: str):
        self.source = source
        self.message = message
        self.offset = 0

    def fail(self) -> NoReturn:
        self.source.fail(self.message, self.offset)

    def take(self, text: str) -> bool:
        if not self.source.text.startswith(text, self.offset):
            return False
        self.offset += len(text)
        return True

    def require(self, text: str) -> None:
        if not self.take(text):
            self.fail()

    def match(self, pattern: str) -> str:
        match = re.compile(pattern).match(self.source.text, self.offset)
        if match is None:
            self.fail()
        self.offset = match.end()
        return match[0]

    def spaces(self) -> str:
        return self.match(r"[ \t]*")

    def layout(self) -> str:
        return self.match(r"[ \t\n]*")

    def end(self) -> None:
        if self.offset != len(self.source.text):
            self.fail()
