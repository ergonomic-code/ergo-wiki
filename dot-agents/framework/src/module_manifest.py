"""Зависимости модуля, объявленные в его манифесте."""

from pathlib import Path
import re

import yaml

from context_document import ContextError, read_text
from string_values import is_nonempty_string_without_nul, validate_unique_strings


MANIFEST = "module.yaml"
MODULE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def module_dependencies(module_dir: Path) -> tuple[str, ...]:
    path = module_dir / MANIFEST
    text = read_text(path)
    return parse_dependencies(text, path)


def parse_dependencies(text: str, path: Path) -> tuple[str, ...]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ContextError(f"Некорректный YAML в {path}: {error}") from error
    if not isinstance(data, dict):
        raise ContextError(f"{path}: ожидается YAML-объект")
    if set(data) != {"dependencies"}:
        raise ContextError(f"{path}: ожидается единственное поле dependencies")
    values = data["dependencies"]
    if not isinstance(values, list) or not all(is_nonempty_string_without_nul(value) for value in values):
        raise ContextError(f"{path}: dependencies должен быть списком непустых строк")
    dependencies = tuple(values)
    validate_unique_strings(dependencies, path, "dependencies")
    if any(not MODULE_ID.fullmatch(value) for value in dependencies):
        raise ContextError(f"{path}: dependencies должен быть списком идентификаторов модулей")
    return dependencies
