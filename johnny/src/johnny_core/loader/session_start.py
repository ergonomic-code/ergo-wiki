"""Загрузка всех установленных точек входа без исполнения кода модулей."""

import argparse
import os
from dataclasses import dataclass
from pathlib import Path
import shlex
import sys

from jinja2 import Environment, StrictUndefined, TemplateError

from johnny_core.platform.context_document import ContextError, read_text
from johnny_core.project_conf.configuration import read_project_configuration


ENTRYPOINT = "src/entrypoint.md"
CONTEXT_PROTOCOL = Path(__file__).resolve().parents[3] / "agent-context/context-protocol.md"


@dataclass(frozen=True)
class ModuleContext:
    name: str
    source: Path
    content: str


def load_context(
    project_root: Path,
    config_path: Path | None = None,
    johnny_root: Path | None = None,
    *,
    runner: Path,
) -> str:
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
            runner_command=shlex.quote(str(runner.resolve())),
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


def main(args: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=os.environ.get("JOHNNY_CONFIG_PATH"),
                        help="Конфигурация; по умолчанию .agents/johnny.yaml от корня проекта")
    parser.add_argument("--johnny-root", type=Path, default=os.environ.get("JOHNNY_ROOT"),
                        help="Каталог Johnny; по умолчанию .agents/johnny от корня проекта")
    project_root = os.environ.get("JOHNNY_PROJECT_ROOT")
    runner = os.environ.get("JOHNNY_RUNNER")
    parser.add_argument("--project-root", type=Path, default=project_root, required=not project_root)
    parser.add_argument("--runner", type=Path, default=runner, required=not runner,
                        help="Установленный раннер проекта")
    options = parser.parse_args(args)
    try:
        context = load_context(options.project_root, options.config, options.johnny_root, runner=options.runner)
    except (ContextError, OSError, RuntimeError) as error:
        print(f"Ошибка загрузки контекста: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(context)
    return 0
