import json
from pathlib import Path
import subprocess
import sys


MODULE = Path(__file__).resolve().parents[1]
FRAMEWORK = MODULE.parents[2] / "johnny/framework"


def test_start_hook_announces_module_then_task_loader_reads_target_project(tmp_path):
    project = tmp_path / "target project"
    agents = project / ".agents"
    agents.mkdir(parents=True)
    module_link = agents / "task-module"
    module_link.symlink_to(MODULE, target_is_directory=True)
    config = agents / "ergo.yaml"
    config.write_text(json.dumps({"modules": ["task-module"]}), encoding="utf-8")
    task = project / "devlog/007.1-export"
    task.mkdir(parents=True)
    (task / "010-task-brief.md").write_text("TASK_BRIEF", encoding="utf-8")

    start = subprocess.run(
        [sys.executable, str(FRAMEWORK / "src/session_start.py"), "--config", str(config), "--project-root", str(project)],
        cwd=tmp_path, capture_output=True, text=True,
    )
    context = subprocess.run(
        [sys.executable, str(module_link / "src/scripts/load_task_context.py"), "--project-root", str(project)],
        input="007.1\nПродолжи", cwd=tmp_path, capture_output=True, text=True,
    )

    assert start.returncode == 0, start.stderr
    assert str(MODULE / "src/entrypoint.md") in start.stdout
    assert (MODULE / "src/entrypoint.md").read_text() in start.stdout
    assert f"project_root: {project.resolve()}\n" in start.stdout
    assert "TASK_BRIEF" not in start.stdout
    assert context.returncode == 0, context.stderr
    assert "Active task: `devlog/007.1-export`" in context.stdout
    assert "TASK_BRIEF" in context.stdout
