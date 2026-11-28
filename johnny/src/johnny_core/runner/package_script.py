"""Выполнение указанного файла как __main__ в контексте его Python-пакета."""

import importlib
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys


def main() -> None:
    _, script, package, *args = sys.argv
    sys.argv[:] = [script, *args]
    importlib.import_module(package)

    module_name = f"{package}.{Path(script).stem.replace('.', '_')}"
    spec = spec_from_file_location(module_name, script)
    module = module_from_spec(spec)
    module.__name__ = "__main__"
    sys.modules["__main__"] = module
    exec(spec.loader.get_code(module_name), module.__dict__)


if __name__ == "__main__":
    main()
