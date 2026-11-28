"""Ограничения строковых значений конфигурации."""

from pathlib import Path

from johnny_core.platform.context_document import ContextError


def is_nonempty_string_without_nul(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def validate_unique_strings(values: tuple[str, ...], path: Path, field: str) -> None:
    if len(values) != len(set(values)):
        raise ContextError(f"{path}: повторяющиеся значения в {field}")
