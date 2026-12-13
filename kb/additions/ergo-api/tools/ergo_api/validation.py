from .diagnostics import Diagnostic, ParseError
from .parser import parse_document


def validate_document(text: str) -> tuple[Diagnostic, ...]:
    try:
        parse_document(text)
    except ParseError as error:
        return error.diagnostics
    return ()
