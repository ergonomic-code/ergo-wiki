"""Выбор активной директории по явно указанному коду задачи."""

from pathlib import Path
import re


TASK_ID = r"[^\W_]+(?:\.[^\W_]+)*"
TASK_DIRECTORY = re.compile(rf"^(?P<id>{TASK_ID})(?:-.+)?$")
STANDALONE_ID = re.compile(
    rf"(?m)(?:^|\\n)[ \t]*(?P<id>{TASK_ID})[ \t]*(?=$|\\n)"
)
SKILL_ID = re.compile(
    r"(?:`?\$[A-Za-z0-9][A-Za-z0-9_-]*`?"
    r"|`?(?:[^\s`]+/)?skills/[^\s`]+/SKILL\.md`?)"
    rf"\s+(?P<id>{TASK_ID})(?![\w.-])"
)


def directory_task_id(path: Path) -> str | None:
    match = TASK_DIRECTORY.fullmatch(path.name)
    return match.group("id") if match else None


def active_directories(project_root: Path) -> tuple[Path, ...]:
    devlog = project_root / "devlog"
    if not devlog.exists():
        return ()
    return tuple(sorted(
        path for path in devlog.iterdir()
        if path.is_dir() and path.name not in {"done", "on-hold"}
    ))


def referenced_task_ids(prompt: str) -> set[str]:
    return {
        match.group("id")
        for pattern in (STANDALONE_ID, SKILL_ID)
        for match in pattern.finditer(prompt)
    }


def select_task(prompt: str, directories: tuple[Path, ...]) -> Path | None:
    references = referenced_task_ids(prompt)
    candidates = tuple(path for path in directories if directory_task_id(path) in references)
    if not candidates:
        return None
    if len(candidates) > 1:
        names = ", ".join(path.name for path in candidates)
        raise ValueError(
            f"Неоднозначная задача: {names}. Укажите один код задачи; "
            "если код повторяется у разных директорий, устраните повторение."
        )
    return candidates[0]


def resolve_task(prompt: str, project_root: Path) -> Path | None:
    return select_task(prompt, active_directories(project_root))
