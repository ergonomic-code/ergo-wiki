from dataclasses import dataclass

from .model.source import Position


@dataclass(frozen=True)
class Diagnostic:
    position: Position
    message: str

    def __str__(self) -> str:
        return f"строка {self.position.line}: {self.message} (столбец {self.position.column})"


class ParseError(ValueError):
    def __init__(self, diagnostics: tuple[Diagnostic, ...]):
        self.diagnostics = diagnostics
        super().__init__("\n".join(map(str, diagnostics)))
