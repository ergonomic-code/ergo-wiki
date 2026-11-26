#!/usr/bin/env python3
"""Загрузка всех установленных точек входа без исполнения кода модулей."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys

from jinja2 import Environment, StrictUndefined, TemplateError

from context_document import ContextError, read_text
from project_configuration import read_project_configuration


ENTRYPOINT = "src/entrypoint.md"
CONTEXT_PROTOCOL = Path(__file__).resolve().parents[1] / "agent-context/context-protocol.md"


@dataclass(frozen=True)
class ModuleContext:
    name: str
    source: Path
    content: str


def load_context(project_root: Path, config_path: Path | None, johnny_root: Path | None = None) -> str:
    project_root = project_root.resolve()
    johnny_root = (project_root / (johnny_root or ".agents/johnny")).resolve()
    config_path = (project_root / (config_path or ".agents/johnny.yaml")).resolve()
    config = read_project_configuration(config_path)
    modules = tuple(load_module_context(module) for module in config.modules)
    environment = Environment(trim_blocks=True, lstrip_blocks=True, undefined=StrictUndefined)
    try:
        template = environment.from_string(read_text(CONTEXT_PROTOCOL))
        return template.render(
            project_root=project_root,
            johnny_root=johnny_root,
            config_path=config_path,
            context_roots=config.context_roots,
            modules=modules,
        ).rstrip()
    except TemplateError as error:
        raise ContextError(f"Ошибка шаблона {CONTEXT_PROTOCOL}: {error}") from error


def load_module_context(module_dir: Path) -> ModuleContext:
    source = (module_dir / ENTRYPOINT).resolve()
    try:
        content = read_text(source)
    except ContextError as error:
        raise ContextError(f"Модуль {module_dir}: {error}") from error
    return ModuleContext(module_dir.name, source, content)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="Конфигурация; по умолчанию .agents/johnny.yaml от корня проекта")
    parser.add_argument("--johnny-root", type=Path, help="Каталог Johnny; по умолчанию .agents/johnny от корня проекта")
    parser.add_argument("--project-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        context = load_context(args.project_root, args.config, args.johnny_root)
    except (ContextError, OSError, RuntimeError) as error:
        print(f"Ошибка загрузки контекста: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(context)
    return 0


if __name__ == "__main__":
    sys.exit(main())
