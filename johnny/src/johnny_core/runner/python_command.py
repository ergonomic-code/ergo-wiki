"""Запуск команды с исходниками модуля и его зависимостей в PYTHONPATH."""

import os
from pathlib import Path
import sys

from johnny_core.platform.context_document import ContextError
from johnny_core.modules.commands import ModuleCommand


def run_python_command(
    command: ModuleCommand, dependencies: tuple[Path, ...], args: list[str], project_root: Path,
) -> None:
    script = command.script
    if not script.resolve().is_relative_to(command.module) or not script.is_file():
        raise ContextError(f"Команда {command.name}: ожидается файл внутри модуля: {script}")

    sources = [str(module / "src") for module in (command.module, *dependencies)]
    if inherited := os.environ.get("PYTHONPATH"):
        sources.append(inherited)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sources), JOHNNY_PROJECT_ROOT=str(project_root))

    invocation = [str(script)]
    package_parts = script.parent.relative_to(command.module / "src").parts
    if (command.package_dir / "__init__.py").is_file() and all("." not in part for part in package_parts):
        package = ".".join(package_parts)
        launcher = Path(__file__).with_name("package_script.py")
        invocation = ["-P", str(launcher), str(script), package]
    os.execve(sys.executable, [sys.executable, *invocation, *args], env)
