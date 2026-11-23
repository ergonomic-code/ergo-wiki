"""Состав подключений проекта и разрешение путей модулей и корней контекста."""

from dataclasses import dataclass
from pathlib import Path
import re

import yaml

from context_document import ContextError, read_text
from string_values import is_nonempty_string_without_nul, validate_unique_strings


CONTEXT_ROOT_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class ContextRoot:
    name: str
    path: Path


@dataclass(frozen=True)
class ProjectConfiguration:
    modules: tuple[Path, ...]
    context_roots: tuple[ContextRoot, ...]


@dataclass(frozen=True)
class ProjectConfigurationSpec:
    modules: tuple[str, ...]
    context_roots: tuple[tuple[str, str], ...]


def parse_project_configuration(text: str, path: Path) -> ProjectConfigurationSpec:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ContextError(f"Некорректный YAML в {path}: {error}") from error
    if not isinstance(data, dict):
        raise ContextError(f"{path}: ожидается YAML-объект")
    if "modules" not in data or set(data) - {"modules", "context_roots"}:
        raise ContextError(f"{path}: ожидаются modules и необязательное context_roots")
    module_values = data["modules"]
    if not isinstance(module_values, list) or not all(
        is_nonempty_string_without_nul(value) for value in module_values
    ):
        raise ContextError(f"{path}: modules должен быть списком непустых строк")
    modules = tuple(module_values)
    validate_unique_strings(modules, path, "modules")
    root_values = data.get("context_roots", {})
    if not isinstance(root_values, dict):
        raise ContextError(f"{path}: context_roots должен быть YAML-объектом")
    roots = []
    for name, value in root_values.items():
        if not isinstance(name, str) or not CONTEXT_ROOT_NAME.fullmatch(name):
            raise ContextError(f"{path}: недопустимое имя корня {name!r}")
        if not is_nonempty_string_without_nul(value):
            raise ContextError(f"{path}: путь корня {name} должен быть непустой строкой")
        roots.append((name, value))
    return ProjectConfigurationSpec(modules, tuple(roots))


def resolve_context_root(name: str, value: str, config_path: Path) -> ContextRoot:
    resolved = (config_path.parent / value).resolve()
    if not resolved.is_dir():
        raise ContextError(f"{config_path}: корень {name} не является каталогом: {resolved}")
    return ContextRoot(name, resolved)


def read_project_configuration(path: Path) -> ProjectConfiguration:
    path = path.resolve()
    text = read_text(path)
    config = parse_project_configuration(text, path)
    modules = tuple((path.parent / module).resolve() for module in config.modules)
    validate_unique_modules(modules, path)
    roots = tuple(resolve_context_root(name, value, path) for name, value in config.context_roots)
    return ProjectConfiguration(modules, roots)


def validate_unique_modules(modules: tuple[Path, ...], config_path: Path) -> None:
    if len(modules) != len(set(modules)):
        raise ContextError(f"{config_path}: несколько путей указывают на один модуль")
