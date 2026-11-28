#!/usr/bin/env python3
"""Загрузка правил и текущей памяти выбранной задачи без изменения файлов."""

import argparse
from pathlib import Path
import sys

from .resolve_task import resolve_task


NO_TASK_CONTEXT = "# Контекст активной задачи\n\nActive task: none\n"
CONTEXT_FILES = (
    ("010-task-brief.md", "Бриф задачи", True),
    ("todo.md", "Список подзадач", False),
    ("work-state.md", "Состояние работы", False),
)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeError as error:
        raise ValueError(f"{path}: ожидается текст UTF-8") from error


def read_task_document(task_dir: Path, filename: str, required: bool) -> str:
    path = task_dir / filename
    if not required and not path.exists():
        return ""
    return read_text(path)


def render_document(title: str, source: str, content: str) -> str:
    return f"## {title}\n\nИсточник: `{source}`\n\n{content.rstrip()}\n"


def load_task_context(prompt: str, project_root: Path) -> str:
    project_root = project_root.resolve()
    task_dir = resolve_task(prompt, project_root)
    if task_dir is None:
        return NO_TASK_CONTEXT
    task_path = task_dir.resolve().relative_to(project_root).as_posix()
    rules_path = Path(__file__).resolve().parents[1] / "context.md"
    rules = read_text(rules_path)
    documents = tuple(
        (filename, title, read_task_document(task_dir, filename, required))
        for filename, title, required in CONTEXT_FILES
    )
    sections = [
        f"# Контекст активной задачи\n\nActive task: `{task_path}`\n",
        render_document("Правила task-work-dir", str(rules_path), rules),
    ]
    sections.extend(
        render_document(title, f"{task_path}/{filename}", content)
        for filename, title, content in documents if content.strip()
    )
    return "\n---\n\n".join(sections)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        context = load_task_context(sys.stdin.read(), args.project_root)
    except (OSError, ValueError) as error:
        print(f"Ошибка загрузки контекста задачи: {error}", file=sys.stderr)
        return 1
    sys.stdout.write(context)
    return 0


if __name__ == "__main__":
    sys.exit(main())
