"""Установка проектного раннера Johnny."""

import argparse
from pathlib import Path
import shlex
from tempfile import NamedTemporaryFile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--johnny-root", type=Path, default=Path(".agents/johnny"))
    parser.add_argument("--config", type=Path, default=Path(".agents/johnny.yaml"))
    parser.add_argument("--runner", type=Path, default=Path(".agents/bin/johnny"),
                        help="Путь для установки раннера (по умолчанию: %(default)s от корня проекта)")
    args = parser.parse_args()
    project = args.project_root.resolve(strict=True)
    runner = project / args.runner
    template = Path(__file__).with_name("templates") / "runner.sh.template"
    script = template.read_text(encoding="utf-8").format(
        project_root=shlex.quote(str(project)),
        johnny_root=shlex.quote(str(project / args.johnny_root)),
        config_path=shlex.quote(str(project / args.config)),
    )
    runner.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=runner.parent, delete=False) as file:
        file.write(script)
    generated = Path(file.name)
    try:
        generated.chmod(0o755)
        generated.replace(runner)
    finally:
        generated.unlink(missing_ok=True)
    print(runner)


if __name__ == "__main__":
    main()
