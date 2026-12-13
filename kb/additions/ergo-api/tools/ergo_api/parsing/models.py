import re

from ..model.document import Model
from .rules import parse_rules
from .source import Cursor, NAME, Source, combine, split_at
from .types import RESERVED_MODEL_NAMES, read_type


MODEL = re.compile(rf"Model[ \t]+(?P<name>{NAME})[ \t]*=[ \t]*(?P<type>.*)")


def parse_model(lines: tuple[Source, ...], match: re.Match) -> Model:
    if match["name"] in RESERVED_MODEL_NAMES:
        lines[0].fail(f'имя {match["name"]} зарезервировано', match.start("name"))
    body, rules = split_at(lines[1:], "Model Rules:")
    first = lines[0].slice(match.start("type"))
    parts = ((first,) if first.text else ()) + body
    if not parts:
        lines[0].fail("у модели отсутствует тело")
    expression = combine(parts)
    cursor = Cursor(expression, "некорректный тип или поле модели")
    value = read_type(cursor)
    cursor.layout()
    if cursor.offset < len(expression.text):
        expression.fail("после определения модели ожидается конец объявления или Model Rules:", cursor.offset)
    return Model(match["name"], value, parse_rules(rules), span=combine(lines).span())
