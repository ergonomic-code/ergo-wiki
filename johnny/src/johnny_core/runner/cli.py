"""Вызов встроенных команд Johnny и команд подключённых модулей."""

import os
from pathlib import Path
import subprocess
import sys

from johnny_core.platform.context_document import ContextError
from johnny_core.modules.commands import resolve_module_command
from johnny_core.project_conf.configuration import read_project_configuration
from johnny_core.runner.python_command import run_python_command


def project_root() -> Path:
    override = os.environ.get("JOHNNY_PROJECT_ROOT")
    if override:
        return Path(override).resolve()
        
    try:
        gitRepoRoot = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError) as error:
        raise ContextError("Не удалось определить корень проекта через Git. Задайте JOHNNY_PROJECT_ROOT.") from error
        
    return Path(gitRepoRoot.stdout.rstrip("\n"))


def run_session_start(args: list[str]) -> int:
    from johnny_core.loader import session_start

    return session_start.main(args[1:])


BUILTIN_COMMANDS = {"johnny:session-start": run_session_start}


def run_module_command(args: list[str]) -> int:
    try:
        root = project_root()
        config_path = root / (os.environ.get("JOHNNY_CONFIG_PATH") or ".agents/johnny.yaml")
        config = read_project_configuration(config_path)
        command, dependencies = resolve_module_command(args[0], config.modules)
        if command.script.suffix != ".py":
            raise ContextError(f"Команда {command.name}: поддерживаются только файлы .py")
        run_python_command(command, dependencies, args[1:], root)
    except (ContextError, OSError, RuntimeError) as error:
        print(f"Ошибка Johnny: {error}", file=sys.stderr)
        return 1
    return 0


def main(args: list[str]) -> int:
    if not args or args[0] in {"-h", "--help"}:
        print("Использование: johnny [модуль:]команда [аргументы...]", file=sys.stdout if args else sys.stderr)
        return 0 if args else 2

    command = BUILTIN_COMMANDS.get(args[0], run_module_command)
    return command(args)
