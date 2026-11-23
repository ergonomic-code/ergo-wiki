"""Чтение обязательных текстовых источников контекста и диагностика ошибок."""

from pathlib import Path


class ContextError(ValueError):
    """Ошибка входных файлов фреймворка, пригодная для диагностики пользователю."""


def read_text(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ContextError(f"Не удалось прочитать {path}: {error}") from error
    if not text.strip():
        raise ContextError(f"Пустой обязательный файл: {path}")
    return text
