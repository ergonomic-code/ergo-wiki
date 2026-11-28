"""Поиск публичной команды и подключённых зависимостей её модуля."""

from dataclasses import dataclass
from pathlib import Path

from johnny_core.platform.context_document import ContextError
from johnny_core.modules.manifest import ModuleManifest, read_module_manifest


@dataclass(frozen=True)
class ModuleCommand:
    name: str
    relative_path: Path
    module: Path

    @property
    def package_dir(self) -> Path:
        return self.module / "src" / self.module.name.replace("-", "_")

    @property
    def script(self) -> Path:
        return self.package_dir / self.relative_path


def resolve_module_command(reference: str, modules: tuple[Path, ...]) -> tuple[ModuleCommand, tuple[Path, ...]]:
    connected = {module.name: module for module in modules}
    if len(connected) != len(modules):
        raise ContextError("Подключённые модули должны иметь разные идентификаторы")

    module_id, separator, name = reference.partition(":")
    if separator and module_id not in connected:
        raise ContextError(f"Модуль {module_id!r} не подключён")
    candidates = (connected[module_id],) if separator else modules
    command_name = name if separator else reference
    manifests = {module: read_module_manifest(module) for module in candidates}
    matches = [
        ModuleCommand(f"{module.name}:{name}", path, module)
        for module, manifest in manifests.items()
        for name, path in manifest.commands
        if name == command_name
    ]
    if not matches:
        raise ContextError(f"Неизвестная команда {reference!r}")
    if len(matches) > 1:
        choices = ", ".join(command.name for command in matches)
        raise ContextError(f"Неоднозначная команда {reference!r}. Укажите полное имя: {choices}")

    command = matches[0]
    dependencies = collect_dependencies(command.module, connected, manifests)
    return command, dependencies


def collect_dependencies(
    module: Path, connected: dict[str, Path], manifests: dict[Path, ModuleManifest],
) -> tuple[Path, ...]:
    visited = {module}
    pending = [module]
    for current in pending:
        manifest = manifests.get(current) or read_module_manifest(current)
        for name in manifest.dependencies:
            dependency = connected.get(name)
            if dependency is None:
                raise ContextError(f"Модулю {current.name} нужен неподключённый модуль {name}")
            if dependency not in visited:
                visited.add(dependency)
                pending.append(dependency)
    return tuple(pending[1:])
