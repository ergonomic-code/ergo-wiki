from graphlib import CycleError, TopologicalSorter

from .diagnostics import Diagnostic, ParseError
from .model.document import Document, Model
from .model.endpoints import Endpoint
from .model.rules import Rules
from .model.types import Reference
from .parsing.scanner import comments, scan
from .parsing.endpoints import ENDPOINT, parse_endpoint
from .parsing.models import MODEL, parse_model
from .parsing.rules import parse_rules
from .parsing.source import Source, combine, matches_heading, normalize_line_endings, source_lines


def parse_document(text: str) -> Document:
    text = normalize_line_endings(text)
    tokens = scan(text)
    code = "".join(token.source.text if token.kind != "comment" else " " * len(token.source.text) for token in tokens)
    lines = source_lines(code)
    if not lines:
        Source(text).fail("отсутствует объявление ErgoApi")
    declarations = []
    diagnostics = []
    starts = (0,) + tuple(
        index for index, line in enumerate(lines[1:], start=1)
        if matches_heading(line.text, "API Rules:") or ENDPOINT.fullmatch(line.text) or MODEL.fullmatch(line.text)
    ) + (len(lines),)
    for start, end in zip(starts, starts[1:]):
        try:
            declarations.append(parse_declaration(lines[start:end]))
        except ParseError as error:
            diagnostics.extend(error.diagnostics)
    if diagnostics:
        raise ParseError(tuple(diagnostics))
    check_alias_cycles(declarations)
    return Document(tuple(declarations), comments(tokens), span=combine(lines).span())


def parse_declaration(lines: tuple[Source, ...]) -> Model | Endpoint | Rules:
    first = lines[0]
    if matches_heading(first.text, "API Rules:"):
        return parse_rules(lines)
    endpoint = ENDPOINT.fullmatch(first.text)
    if endpoint is not None:
        return parse_endpoint(lines, endpoint)
    model = MODEL.fullmatch(first.text)
    if model is not None:
        return parse_model(lines, model)
    first.fail("объявление должно начинаться с Endpoint, Model или API Rules:")


def check_alias_cycles(declarations: list[Model | Endpoint | Rules]) -> None:
    positions = {}
    dependencies = TopologicalSorter()
    for model in declarations:
        if isinstance(model, Model) and isinstance(model.type, Reference):
            dependencies.add(model.name, model.type.name)
            positions[model.name, model.type.name] = model.type.span.start
    try:
        dependencies.prepare()
    except CycleError as error:
        # graphlib перечисляет рёбра от зависимости к зависимой модели.
        chain = error.args[1][::-1]
        position = positions[chain[-2], chain[-1]]
        raise ParseError((Diagnostic(position, "цикл алиасов: " + " → ".join(chain)),)) from error
