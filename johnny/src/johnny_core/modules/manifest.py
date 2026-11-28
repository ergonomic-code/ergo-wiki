"""Зависимости и команды, объявленные в манифесте модуля."""

from dataclasses import dataclass
from pathlib import Path
import re

import yaml

from johnny_core.platform.context_document import ContextError, read_text
from johnny_core.platform.string_values import is_nonempty_string_without_nul, validate_unique_strings


MANIFEST = "module.yaml"
MODULE_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


@dataclass(frozen=True)
class ModuleManifest:
    dependencies: tuple[str, ...]
    commands: tuple[tuple[str, Path], ...]


def read_module_manifest(module_dir: Path) -> ModuleManifest:
    path = module_dir / MANIFEST
    try:
        path.lstat()
    except FileNotFoundError:
        return ModuleManifest(dependencies=(), commands=())
    return parse_module_manifest(read_text(path), path)


def parse_module_manifest(text: str, path: Path) -> ModuleManifest:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ContextError(f"Некорректный YAML в {path}: {error}") from error
    if not isinstance(data, dict):
        raise ContextError(f"{path}: ожидается YAML-объект")
    return ModuleManifest(
        parse_dependencies(data.get("dependencies", []), path),
        parse_commands(data.get("commands", {}), path),
    )


def parse_dependencies(values: object, path: Path) -> tuple[str, ...]:
    if not isinstance(values, list) or not all(is_nonempty_string_without_nul(value) for value in values):
        raise ContextError(f"{path}: dependencies должен быть списком непустых строк")
    dependencies = tuple(values)
    validate_unique_strings(dependencies, path, "dependencies")
    if any(not MODULE_ID.fullmatch(value) for value in dependencies):
        raise ContextError(f"{path}: dependencies должен быть списком идентификаторов модулей")
    return dependencies


def parse_commands(values: object, path: Path) -> tuple[tuple[str, Path], ...]:
    if not isinstance(values, dict):
        raise ContextError(f"{path}: commands должен быть YAML-объектом")
    commands = []
    for name, value in values.items():
        if not is_nonempty_string_without_nul(name) or ":" in name:
            raise ContextError(f"{path}: недопустимое имя команды {name!r}")
        if value is None:
            value = name.replace("-", "_") + ".py"
        if not is_nonempty_string_without_nul(value):
            raise ContextError(f"{path}: путь команды {name} должен быть непустой строкой или null")
        script = Path(value)
        if script.is_absolute() or ".." in script.parts:
            raise ContextError(f"{path}: путь команды {name} должен быть относительным внутри модуля")
        commands.append((name, script))
    return tuple(commands)
