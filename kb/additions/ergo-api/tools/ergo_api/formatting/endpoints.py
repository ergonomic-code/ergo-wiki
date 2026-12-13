from ..model.endpoints import Endpoint, Header, HeaderLiteral, Parameter, Request, Response, Target
from ..model.values import Literal, Multipart, Value, Wrapped
from .rules import format_rules
from .types import format_type, indent
from .values import format_value


def format_parameter(parameter: Parameter, level: int) -> str:
    return parameter.name + "=" + format_placeholder(parameter.value, level)


def format_placeholder(value: Wrapped | Literal, level: int) -> str:
    if isinstance(value, Wrapped):
        return "{" + format_value(value.value, level) + "}"
    return value.text


def format_header(header: Header, level: int) -> str:
    if isinstance(header.value, HeaderLiteral):
        value = header.value.text
        if not value.startswith("`") and header.value.value.startswith(("//", "{")):
            value = "`" + header.value.value.replace("\\", "\\\\").replace("`", "\\`") + "`"
    else:
        value = format_placeholder(header.value, level)
    return indent(level) + header.name + ": " + value


def format_headers(headers: tuple[Header, ...], level: int) -> str:
    return indent(level) + "Headers:\n" + "\n".join(format_header(header, level + 1) for header in headers)


def format_body(body: Value | Multipart, level: int) -> str:
    return indent(level) + "Body:\n" + indent(level + 1) + format_value(body, level + 1)


def format_request(request: Request) -> str:
    sections = []
    if request.headers:
        sections.append(format_headers(request.headers, 1))
    if request.body is not None:
        sections.append(format_body(request.body, 1))
    return ">" + ("\n" + "\n\n".join(sections) if sections else "")


def format_response(response: Response) -> str:
    text = indent(1) + ", ".join(response.statuses)
    if response.headers:
        return text + "\n" + format_headers(response.headers, 2) + "\n\n" + format_body(response.body, 2)
    return text + "\n" + indent(2) + format_value(response.body, 2)


def format_target(target: Target) -> str:
    segments = (
        segment if isinstance(segment, str) else "{" + segment.name + "=" + format_type(segment.type) + "}"
        for segment in target.segments
    )
    return target.origin + "".join("/" + segment for segment in segments)


def format_endpoint(endpoint: Endpoint) -> str:
    signature = "Endpoint " + endpoint.method + " " + format_target(endpoint.target)
    if endpoint.query_on_separate_lines:
        signature += "\n" + "\n".join(indent(1) + format_parameter(parameter, 1) for parameter in endpoint.query)
    elif endpoint.query:
        signature += "?" + "&".join(format_parameter(parameter, 0) for parameter in endpoint.query)
    if endpoint.request is not None:
        signature += "\n" + format_request(endpoint.request)
    responses = []
    if endpoint.common_response_headers:
        responses.append(format_headers(endpoint.common_response_headers, 1))
    responses.extend(map(format_response, endpoint.responses))
    sections = [signature, "<\n" + "\n\n".join(responses)]
    if endpoint.rules is not None:
        sections.append(format_rules(endpoint.rules, "Endpoint"))
    return "\n\n".join(sections)
