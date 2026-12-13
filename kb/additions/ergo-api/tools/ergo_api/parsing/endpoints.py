import re

from ..model.endpoints import Endpoint, Header, HeaderLiteral, Parameter, PathParameter, Request, Response, Target
from ..model.types import Enumeration, Primitive, Reference
from ..model.values import Literal, Multipart, Part, Value
from .rules import parse_rules
from .source import BACKTICK_TEXT, Cursor, NAME, STATUS, Source, combine, join_types, split_at
from .types import read_type
from .values import parse_value, read_wrapped


HTTP_ORIGIN = r'(?i:https?)://[^\s/?#{}"]+'
PATH = r'/(?:[^\s?{"]|\{[^}\n]*\})*'
ENDPOINT = re.compile(
    r"Endpoint[ \t]+(?P<method>GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|QUERY)[ \t]+"
    rf"(?P<target>{HTTP_ORIGIN}(?:{PATH})?|{PATH})(?:\?(?P<query>.*))?", re.DOTALL
)
FIELD_VALUE = re.compile(r"(?:[^\x00-\x20\x7f](?:[^\x00-\x08\x0a-\x1f\x7f]*[^\x00-\x20\x7f])?)?")


def parse_target(source: Source) -> Target:
    origin = re.match(HTTP_ORIGIN, source.text)
    segments = parse_path(source.slice(origin.end()) if origin else source)
    return Target(origin[0] if origin else "", segments, span=source.span())


def parse_path(source: Source) -> tuple[str | PathParameter, ...]:
    cursor = Cursor(source, "некорректный сегмент пути: ожидается {имя=тип}")
    segments = []
    while cursor.take("/"):
        parameter_start = cursor.offset
        if cursor.take("{"):
            cursor.spaces()
            name = cursor.match(NAME)
            cursor.spaces()
            cursor.require("=")
            start = cursor.offset
            value = read_type(cursor)
            if not isinstance(value, (Primitive, Enumeration, Reference)):
                source.fail("тип сегмента пути должен быть простым типом, Enum или ссылкой на модель", start)
            cursor.require("}")
            segments.append(PathParameter(name, value, span=source.span(parameter_start, cursor.offset)))
        else:
            segments.append(cursor.match(r'[^/{}\s"]*'))
    cursor.end()
    return tuple(segments)


def read_parameter(cursor: Cursor) -> Parameter:
    start = cursor.offset
    name = cursor.match(NAME)
    cursor.require("=")
    if cursor.source.text.startswith("{", cursor.offset):
        value = read_wrapped(cursor)
    else:
        value_start = cursor.offset
        text = cursor.match(r"(?:[A-Za-z0-9._~!$'()*+,;=:@/?-]|%[0-9A-Fa-f]{2})+")
        value = Literal(text, span=cursor.source.span(value_start, cursor.offset))
    return Parameter(name, value, span=cursor.source.span(start, cursor.offset))


def parse_inline_query(source: Source) -> tuple[Parameter, ...]:
    cursor = Cursor(source, "некорректный параметр запроса")
    parameters = [read_parameter(cursor)]
    while cursor.take("&"):
        parameters.append(read_parameter(cursor))
    cursor.end()
    return tuple(parameters)


def parse_query_parameter(source: Source) -> Parameter:
    cursor = Cursor(source, "некорректный параметр запроса")
    parameter = read_parameter(cursor)
    cursor.spaces()
    cursor.end()
    return parameter


def read_header_literal(cursor: Cursor) -> HeaderLiteral:
    start = cursor.offset
    if cursor.source.text.startswith("`", start):
        text = cursor.match(BACKTICK_TEXT)
        value = re.sub(r"\\([\\`])", r"\1", text[1:-1])
    else:
        text = value = cursor.match(r".+")
    if FIELD_VALUE.fullmatch(value) is None:
        cursor.source.fail("значение заголовка должно соответствовать field-value из RFC 9110, § 5.5", start)
    return HeaderLiteral(value, text, span=cursor.source.span(start, cursor.offset))


def parse_header(source: Source) -> Header:
    cursor = Cursor(source, 'ожидался заголовок в формате Имя: значение, Имя: `значение` или Имя: {Тип}')
    name = cursor.match(NAME)
    cursor.require(":")
    cursor.spaces()
    start = cursor.offset
    if source.text.startswith("{", start):
        value = read_wrapped(cursor)
    else:
        value = read_header_literal(cursor)
    cursor.end()
    return Header(name, value, span=source.span())


def parse_headers(lines: tuple[Source, ...], common_names: frozenset[str] = frozenset()) -> tuple[Header, ...]:
    if len(lines) == 1:
        lines[0].fail("Headers: должен содержать хотя бы один заголовок")
    headers = []
    for line in lines[1:]:
        header = parse_header(line)
        if header.name.lower() in common_names:
            line.fail(f"заголовок {header.name} уже указан в общих заголовках ответа")
        headers.append(header)
    return tuple(headers)


def parse_part(source: Source) -> Part:
    cursor = Cursor(source, "некорректная часть составного тела")
    name = cursor.match(NAME)
    cursor.spaces()
    cursor.require(":")
    cursor.spaces()
    value = parse_value(source.slice(cursor.offset), "part", cursor.message)
    return Part(name, value, span=source.span())


def parse_body(lines: tuple[Source, ...]) -> Value | Multipart | None:
    if not lines:
        return None
    if len(lines) == 1:
        lines[0].fail("Body: должен содержать описание тела запроса")
    if lines[1].text == "multipart/form-data":
        if len(lines) == 2:
            lines[1].fail("multipart/form-data должен содержать хотя бы одну часть")
        return Multipart(tuple(map(parse_part, lines[2:])), span=combine(lines[1:]).span())
    if len(lines) > 2:
        lines[2].fail("после описания тела запроса ожидался ответ")
    return parse_value(lines[1], "request", "некорректное описание тела запроса")


def parse_request(lines: tuple[Source, ...]) -> Request | None:
    if not lines:
        return None
    if len(lines) == 1:
        lines[0].fail("после > ожидается секция Headers: или Body:")
    headers, body = split_at(lines[1:], "Body:")
    if headers and headers[0].text != "Headers:":
        headers[0].fail("ожидался заголовок секции Headers: или Body: с переводом строки после двоеточия")
    return Request(parse_headers(headers), parse_body(body), span=combine(lines).span())


def parse_response(lines: tuple[Source, ...], common_names: frozenset[str]) -> Response:
    status = STATUS.match(lines[0].text)
    codes = tuple(code.strip() for code in status["codes"].split(","))
    headers = ()
    content = lines[1:]
    if status.end() < len(lines[0].text):
        content = (lines[0].slice(status.end()), *content)
    elif not content:
        lines[0].fail("вариант ответа должен содержать описание тела или none")
    elif content[0].text == "Body:":
        content[0].fail("секцию Body: указывают только после заголовков варианта ответа")
    elif content[0].text == "Headers:":
        header_section, body_section = split_at(content, "Body:")
        if not body_section:
            header_section[0].fail("после заголовков варианта ответа ожидается секция Body:")
        headers = parse_headers(header_section, common_names)
        content = body_section[1:]
        if not content:
            body_section[0].fail("после Body: ожидается описание тела или none")

    body = parse_value(content[0], "response", "некорректный тип тела ответа")
    if len(content) > 1:
        content[1].fail("ожидался следующий код статуса")
    return Response(codes, body, headers, span=combine(lines).span())


def parse_responses(lines: tuple[Source, ...], endpoint: Source) -> tuple[tuple[Header, ...], tuple[Response, ...]]:
    if not lines:
        endpoint.fail("эндпоинт должен содержать маркер ответа <")
    boundaries = [index for index, line in enumerate(lines) if STATUS.match(line.text)]
    boundaries.append(len(lines))
    common = lines[1:boundaries[0]]
    if common and common[0].text != "Headers:":
        lines[0].fail("после < ожидается секция Headers: или код статуса")
    headers = parse_headers(common)
    if len(boundaries) == 1:
        lines[0].fail("нужен хотя бы один вариант ответа с кодом статуса")
    common_names = frozenset(header.name.lower() for header in headers)
    responses = tuple(parse_response(lines[start:end], common_names)
                      for start, end in zip(boundaries, boundaries[1:]))
    return headers, responses


def parse_endpoint(lines: tuple[Source, ...], match: re.Match) -> Endpoint:
    target = parse_target(lines[0].slice(match.start("target"), match.end("target")))
    body, rules = split_at(lines[1:], "Endpoint Rules:")
    content = join_types((lines[0], *body), first_offset=match.end("target"))
    signature = content[0]
    match = ENDPOINT.fullmatch(signature.text)
    before_response, response = split_at(content[1:], "<")
    query_lines, request = split_at(before_response, ">")
    query_text = match["query"]
    if query_text is not None:
        if not query_text:
            signature.fail("после ? ожидается параметр запроса в той же строке", match.start("query") - 1)
        if query_lines:
            query_lines[0].fail("параметры запроса должны быть либо все в сигнатуре, либо все на отдельных строках")
        parameters = parse_inline_query(signature.slice(match.start("query")))
    else:
        parameters = tuple(map(parse_query_parameter, query_lines))
    parsed_request = parse_request(request)
    common_headers, responses = parse_responses(response, lines[0])
    return Endpoint(
        match["method"], target, parameters, bool(query_lines),
        parsed_request, responses, parse_rules(rules),
        common_response_headers=common_headers, span=combine(lines).span(),
    )
