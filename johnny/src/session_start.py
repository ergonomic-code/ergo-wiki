#!/usr/bin/env python3
"""Загрузка всех установленных точек входа без исполнения кода модулей."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

from context_document import ContextError, read_text
from project_configuration import ContextRoot, read_project_configuration


ENTRYPOINT = "src/entrypoint.md"
CONTEXT_PROTOCOL = Path(__file__).resolve().parents[1] / "templates/context-protocol.md"


@dataclass(frozen=True)
class FrameworkPaths:
    project_root: Path
    framework_root: Path
    config_path: Path


@dataclass(frozen=True)
class ModuleContext:
    name: str
    source: Path
    content: str


def load_context(project_root: Path, config_path: Path | None, framework_root: Path | None = None) -> str:
    project_root = project_root.resolve()
    paths = FrameworkPaths(
        project_root=project_root,
        framework_root=(project_root / (framework_root or ".agents/ergo")).resolve(),
        config_path=(project_root / (config_path or ".agents/ergo.yaml")).resolve(),
    )
    config = read_project_configuration(paths.config_path)
    chunks = tuple(load_module_context(module) for module in config.modules)
    protocol_template = read_text(CONTEXT_PROTOCOL)
    return render_context(chunks, config.context_roots, paths, protocol_template)


def load_module_context(module_dir: Path) -> ModuleContext:
    source = (module_dir / ENTRYPOINT).resolve()
    try:
        content = read_text(source)
    except ContextError as error:
        raise ContextError(f"Модуль {module_dir}: {error}") from error
    return ModuleContext(module_dir.name, source, content)


def render_module_context(module: ModuleContext) -> str:
    return (
        f"Начало модуля: {module.name}\nИсточник: {module.source}\n\n"
        f"{module.content}\n\nКонец модуля: {module.name}"
    )


def render_context(
    chunks: tuple[ModuleContext, ...], roots: tuple[ContextRoot, ...], paths: FrameworkPaths,
    protocol_template: str,
) -> str:
    protocol = protocol_template.format(
        project_root=paths.project_root,
        framework_root=paths.framework_root,
        config_path=paths.config_path,
        context_roots="\n".join(f"context_root.{root.name}: {root.path}" for root in roots),
    )
    return "\n\n---\n\n".join([
        protocol.rstrip(),
        *(render_module_context(module) for module in chunks),
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="Конфигурация; по умолчанию .agents/ergo.yaml от корня проекта")
    parser.add_argument("--framework-root", type=Path, help="Корень рабочей копии репозитория; по умолчанию .agents/ergo от корня проекта")
    parser.add_argument("--project-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        context = load_context(args.project_root, args.config, args.framework_root)
    except (ContextError, OSError, RuntimeError) as error:
        print(f"Ошибка загрузки контекста: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(context)
    return 0


if __name__ == "__main__":
    sys.exit(main())
