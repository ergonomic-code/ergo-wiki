import re
from dataclasses import replace

from ..model.rules import Rule, Rules
from ..model.source import Span
from .source import RULE_MARKER, Source, combine, matches_heading


def parse_rules(lines: tuple[Source, ...]) -> Rules | None:
    if not lines:
        return None
    heading = lines[0]
    prefix = re.match(r"(?:Model|Endpoint|API)[ \t]+Rules:[ \t]*", heading.text)
    if prefix.end() != len(heading.text):
        heading.fail("пункт правила должен начинаться с новой строки", prefix.end())
    content = lines[1:]
    if not content:
        heading.fail(f"{heading.text} должен содержать хотя бы один пункт")
    items = []
    for line in content:
        if line.column == 1 and (prefix := RULE_MARKER.match(line.text)):
            text = line.text[prefix.end():].lstrip()
            if not text:
                line.fail("пункты правил должны содержать текст")
            items.append(Rule(text, prefix["marker"], span=line.span()))
        elif items and not any(
            matches_heading(line.text, heading) for heading in ("Model Rules:", "Endpoint Rules:", "API Rules:")
        ):
            items[-1] = replace(items[-1], text=items[-1].text + "\n" + line.text,
                                span=Span(items[-1].span.start, line.span().end))
        else:
            line.fail(f"после {heading.text} ожидаются пункты с маркером '- ', '1. ' или '1) ' в начале строки")
    return Rules(tuple(items), span=combine(lines).span())
