from ..model.endpoints import Endpoint, Header, HeaderLiteral, Parameter, Request, Response, Target
from ..model.values import Literal, Wrapped
from .rules import format_rules
from .types import format_type, indent
from .values import format_value


def format_parameter(parameter: Parameter, level: int) -> str:
    return parameter.name + "=" + format_placeholder(parameter.value, level)


def format_placeholder(value: Wrapped | Literal, level: int) -> str:
    if isinstance(value, Wrapped):
        return "{" + format_value(value.value, level) + "}"
    return value.text


def format_header(header: Header) -> str:
    if isinstance(header.value, HeaderLiteral):
        value = header.value.text
        if not value.startswith("`") and header.value.value.startswith(("//", "{")):
            value = "`" + header.value.value.replace("\\", "\\\\").replace("`", "\\`") + "`"
    else:
        value = format_placeholder(header.value, 2)
    return indent(2) + header.name + ": " + value


def format_request(request: Request) -> str:
    sections = []
    if request.headers:
        sections.append(indent(1) + "Headers:\n" + "\n".join(map(format_header, request.headers)))
    if request.body is not None:
        sections.append(indent(1) + "Body:\n" + indent(2) + format_value(request.body, 2))
    return ">" + ("\n" + "\n\n".join(sections) if sections else "")


def format_response(response: Response) -> str:
    text = indent(1) + ", ".join(response.statuses)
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
    sections = [signature]
    sections.append("<\n" + "\n\n".join(map(format_response, endpoint.responses)))
    if endpoint.rules is not None:
        sections.append(format_rules(endpoint.rules, "Endpoint"))
    return "\n\n".join(sections)
