import re
from dataclasses import dataclass

from ..model.comments import Comment
from .endpoints import ENDPOINT
from .models import MODEL
from .source import NAME, RULE_MARKER, STATUS, Source


WORD = re.compile(r"[\w.-]+", re.UNICODE)
RULES = re.compile(r"[ \t]*(?:Model|Endpoint|API)[ \t]+Rules:")
SECTION = re.compile(r"(?:>[ \t]+)?(Headers:|Body:)(?:[ \t]+//.*)?[ \t]*")
HEADER = re.compile(rf"[ \t]*{NAME}:[ \t]*")


@dataclass(frozen=True)
class Token:
    kind: str
    source: Source
    start: int
    end: int

    @property
    def significant(self) -> bool:
        return self.kind not in {"space", "newline", "comment"} and not (self.kind == "symbol" and self.source.text in {",", "&", "?", "|"})


def quoted_end(line: str, start: int) -> int:
    quote = line[start]
    offset = start + 1
    while offset < len(line):
        if line[offset] == "\\":
            offset += 2
        elif line[offset] == quote:
            return offset + 1
        else:
            offset += 1
    return len(line)


def scan(text: str) -> tuple[Token, ...]:
    tokens = []
    mode = "code"
    depth = 0
    for number, match in enumerate(re.finditer(r"[^\n]*(?:\n|$)", text), start=1):
        raw = match[0]
        if not raw:
            continue
        line = raw.removesuffix("\n").removesuffix("\r")
        heading = line.lstrip(" \t")
        if RULES.match(line) and depth == 0:
            mode = "rules"
        elif mode in {"rules", "rule_text"}:
            declaration = re.split(r"[ \t]+//", heading, maxsplit=1)[0].rstrip()
            if MODEL.fullmatch(heading) or ENDPOINT.fullmatch(declaration):
                mode = "code"
            elif RULE_MARKER.match(line):
                mode = "rule_text"
        elif re.match(r"Endpoint[ \t]+", heading) or MODEL.fullmatch(heading):
            mode = "code"
            depth = 0
        elif depth == 0:
            if re.match(r"Model[ \t]+", heading):
                mode = "code"
            elif section := SECTION.fullmatch(heading):
                mode = "headers" if section[1] == "Headers:" else "code"
            elif heading.startswith("<") or STATUS.match(heading):
                mode = "code"
        header = HEADER.match(line) if mode == "headers" and depth == 0 else None
        literal_header = header is not None and not line[header.end():].startswith("{")
        line_token_start = len(tokens)
        offset = 0
        while offset < len(line):
            start = offset
            char = line[offset]
            if char in " \t":
                offset += len(re.match(r"[ \t]+", line[offset:])[0])
                kind = "space"
            elif mode == "rule_text":
                offset = len(line)
                kind = "text"
            elif char == '"' or (char == "`" and header and offset == header.end()):
                offset = quoted_end(line, offset)
                kind = "string"
            elif line.startswith("//", offset) and (offset == 0 or line[offset - 1] in " \t"):
                offset = len(line)
                kind = "comment"
            elif word := WORD.match(line, offset):
                offset = word.end()
                kind = "word"
            else:
                offset += 1
                kind = "text" if mode == "rules" or literal_header else "symbol"
                if mode != "rules" and not literal_header:
                    depth += (char == "{") - (char == "}")
                    depth = max(depth, 0)
            tokens.append(Token(kind, Source(line[start:offset], number, start + 1), match.start() + start, match.start() + offset))
        if literal_header:
            value_tokens = [
                index for index in range(line_token_start, len(tokens))
                if tokens[index].source.column > header.end() and tokens[index].kind not in {"space", "comment"}
            ]
            if value_tokens:
                first, last = value_tokens[0], value_tokens[-1]
                start, end = tokens[first].start, tokens[last].end
                tokens[first:last + 1] = [Token("literal", Source(line[start - match.start():end - match.start()], number,
                                                               start - match.start() + 1), start, end)]
        if len(raw) > len(line):
            tokens.append(Token("newline", Source(raw[len(line):], number, len(line) + 1), match.start() + len(line), match.end()))
    return tuple(tokens)


def comments(tokens: tuple[Token, ...]) -> tuple[Comment, ...]:
    result = []
    anchor = 0
    standalone = True
    for token in tokens:
        if token.kind == "comment":
            result.append(Comment(anchor, token.source.text, standalone, span=token.source.span()))
        elif token.kind == "newline":
            standalone = True
        elif token.kind != "space":
            anchor += token.significant
            standalone = False
    return tuple(result)
