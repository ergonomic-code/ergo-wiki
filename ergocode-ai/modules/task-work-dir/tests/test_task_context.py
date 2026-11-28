import os
from pathlib import Path
import subprocess
import sys

import pytest


MODULE = Path(__file__).resolve().parents[1]


def make_task(project, name, brief="Требуется экспорт событий"):
    task = project / "devlog" / name
    task.mkdir(parents=True)
    (task / "010-task-brief.md").write_text(brief, encoding="utf-8")
    return task


def load_context(project, prompt):
    return subprocess.run(
        [sys.executable, "-m", "task_work_dir.load_task_context",
         "--project-root", str(project)],
        env=dict(os.environ, PYTHONPATH=str(MODULE / "src")),
        input=prompt, cwd=project.parent, capture_output=True, text=True,
    )


def test_continuation_loads_brief_progress_state_and_rules(tmp_path):
    project = tmp_path / "project with spaces"
    task = make_task(project, "001.02-export")
    (task / "todo.md").write_text("- [x] Исследовано\n- [ ] Реализовать экспорт\n")
    (task / "work-state.md").write_text("Продолжить с проверки формата событий\n")
    (task / "030-solution-brief.md").write_text("NOT_LOADED_AUTOMATICALLY")
    (task / "change-log.md").write_text("HISTORY_NOT_LOADED")
    make_task(project, "001-parent", "PARENT_NOT_LOADED")

    result = load_context(project, "001.02\nПродолжи работу")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "Active task: `devlog/001.02-export`" in result.stdout
    assert "Требуется экспорт событий" in result.stdout
    assert "[x] Исследовано" in result.stdout
    assert "Продолжить с проверки формата событий" in result.stdout
    assert (MODULE / "src/context.md").read_text() in result.stdout
    assert "devlog/001.02-export/work-state.md" in result.stdout
    assert "NOT_LOADED" not in result.stdout


@pytest.mark.parametrize("prompt", ["001.02", "$work 001.02", "`skills/work/SKILL.md` 001.02"])
def test_full_code_selects_subtask_without_numeric_conversion(tmp_path, prompt):
    make_task(tmp_path, "001.02-export", "SELECTED")
    make_task(tmp_path, "001-parent", "PARENT")
    make_task(tmp_path, "1.2-other", "OTHER")

    result = load_context(tmp_path, prompt)

    assert result.returncode == 0, result.stderr
    assert "SELECTED" in result.stdout
    assert "PARENT" not in result.stdout
    assert "OTHER" not in result.stdout


@pytest.mark.parametrize("prompt", ["Исправь 123 ошибки", "999", "123.1", "$work 123-foo"])
def test_no_recognized_reference_does_not_choose_an_arbitrary_task(tmp_path, prompt):
    make_task(tmp_path, "123-export")
    result = load_context(tmp_path, prompt)
    assert result.returncode == 0, result.stderr
    assert "Active task: none" in result.stdout


def test_project_without_task_directory_has_no_active_task(tmp_path):
    result = load_context(tmp_path, "123")
    assert result.returncode == 0, result.stderr
    assert "Active task: none" in result.stdout


def test_archived_tasks_are_not_selected(tmp_path):
    make_task(tmp_path, "done/123-export")
    make_task(tmp_path, "on-hold/456-export")
    result = load_context(tmp_path, "123\n456")
    assert result.returncode == 0, result.stderr
    assert "Active task: none" in result.stdout


def test_brief_is_enough_when_optional_context_files_are_absent(tmp_path):
    make_task(tmp_path, "123-export")
    result = load_context(tmp_path, "123")
    assert result.returncode == 0, result.stderr
    assert "Требуется экспорт событий" in result.stdout
    assert "Источник: `devlog/123-export/todo.md`" not in result.stdout


@pytest.mark.parametrize("broken", ["missing-brief", "invalid-state", "state-directory"])
def test_unreadable_task_context_is_an_error_without_partial_output(tmp_path, broken):
    task = make_task(tmp_path, "123-export")
    if broken == "missing-brief":
        (task / "010-task-brief.md").unlink()
    elif broken == "invalid-state":
        (task / "work-state.md").write_bytes(b"\xff")
    else:
        (task / "work-state.md").mkdir()

    result = load_context(tmp_path, "123")

    assert result.returncode != 0
    assert result.stdout == ""
    assert "123-export" in result.stderr
    assert "Traceback" not in result.stderr


def test_multiple_candidates_require_one_explicit_code_in_first_increment(tmp_path):
    make_task(tmp_path, "123-first")
    make_task(tmp_path, "456-second")
    result = load_context(tmp_path, "123\n456")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "123" in result.stderr and "456" in result.stderr
    assert "Укажите один код задачи" in result.stderr


def test_duplicate_task_code_is_not_reported_as_absence_of_task(tmp_path):
    make_task(tmp_path, "123-first")
    make_task(tmp_path, "123-second")
    result = load_context(tmp_path, "123")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "123-first" in result.stderr and "123-second" in result.stderr
