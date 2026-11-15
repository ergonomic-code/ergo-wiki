import json
from pathlib import Path
import shlex
import shutil
import subprocess
import tomllib

import pytest


DOT_AGENTS = Path(__file__).resolve().parents[2]


@pytest.fixture
def framework_checkout(tmp_path):
    checkout = tmp_path / "shared checkout"
    framework = checkout / "dot-agents/framework/src"
    framework.mkdir(parents=True)
    for source in (DOT_AGENTS / "framework/src").glob("*.py"):
        shutil.copyfile(source, framework / source.name)
    shutil.copytree(DOT_AGENTS / "framework/templates", framework.parent / "templates")
    module = checkout / "dot-agents/modules/sample"
    (module / "src").mkdir(parents=True)
    (module / "src/entrypoint.md").write_text("HOOK_CONTEXT\n", encoding="utf-8")
    return checkout


def connect_project(project, checkout, checkout_path=".agents/ergo"):
    (project / ".agents").mkdir(parents=True)
    (project / checkout_path).symlink_to(checkout, target_is_directory=True)
    (project / ".agents/ergo.yaml").write_text(
        json.dumps({"modules": [f"{Path(checkout_path).name}/dot-agents/modules/sample"]}),
        encoding="utf-8",
    )


def run_hook(cwd, checkout_path=".agents/ergo"):
    template = DOT_AGENTS / "installer/templates/codex-hooks.toml.template"
    rendered = template.read_text(encoding="utf-8").replace(
        "{{session_start_path}}",
        shlex.quote(f"{checkout_path}/dot-agents/framework/src/session_start.py"),
    )
    hook = tomllib.loads(rendered)
    handler = hook["hooks"]["SessionStart"][0]["hooks"][0]
    assert handler["additionalContextLimit"] == 0
    command = handler["command"]
    return subprocess.run(
        ["bash", "-c", command], cwd=cwd,
        input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(cwd)}),
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.parametrize("checkout_path", [".agents/ergo", ".agents/ergo '$HOME `false`"])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("with_git", [False, True])
def test_hook_loads_project_from_root_or_nested_directory(
    tmp_path, framework_checkout, checkout_path, nested, with_git,
):
    project = tmp_path / "target project '$HOME `false`"
    connect_project(project, framework_checkout, checkout_path)
    if with_git:
        subprocess.run(["git", "init", "-q", str(project)], check=True)
    cwd = project / "nested/deeper" if nested else project
    cwd.mkdir(parents=True, exist_ok=True)

    result = run_hook(cwd, checkout_path)

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert str(framework_checkout / "dot-agents/modules/sample/src/entrypoint.md") in result.stdout
    assert result.stdout.count(f"project_root: {project.resolve()}\n") == 1


@pytest.mark.parametrize("with_git", [False, True])
def test_git_root_takes_priority_over_nearest_configuration(tmp_path, framework_checkout, with_git):
    outer = tmp_path / "outer"
    connect_project(outer, framework_checkout)
    (outer / ".agents/ergo.yaml").write_text("modules: []\n", encoding="utf-8")
    if with_git:
        subprocess.run(["git", "init", "-q", str(outer)], check=True)
    inner = outer / "inner"
    connect_project(inner, framework_checkout)
    nested = inner / "nested"
    nested.mkdir()

    result = run_hook(nested)

    assert result.returncode == 0, result.stderr
    assert ("HOOK_CONTEXT" in result.stdout) == (not with_git)
    if not with_git:
        assert f"project_root: {inner.resolve()}\n" in result.stdout


def test_missing_configuration_at_git_root_does_not_load_nested_project(tmp_path, framework_checkout):
    outer = tmp_path / "outer"
    connect_project(outer, framework_checkout)
    (outer / ".agents/ergo.yaml").unlink()
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    inner = outer / "inner"
    connect_project(inner, framework_checkout)

    result = run_hook(inner)

    assert result.returncode != 0
    assert result.stdout == ""
    assert str(outer / ".agents/ergo.yaml") in result.stderr


def test_missing_configuration_reports_error_without_context(tmp_path):
    result = run_hook(tmp_path)
    assert result.returncode != 0
    assert result.stdout == ""
    assert ".agents/ergo.yaml" in result.stderr


def test_configuration_symlink_preserves_target_project_root(tmp_path, framework_checkout):
    project = tmp_path / "target"
    connect_project(project, framework_checkout)
    shared_config = framework_checkout / "ergo.yaml"
    shared_config.write_text(json.dumps({"modules": ["dot-agents/modules/sample"]}))
    config = project / ".agents/ergo.yaml"
    config.unlink()
    config.symlink_to(shared_config)

    result = run_hook(project)

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert f"project_root: {project.resolve()}\n" in result.stdout


def test_invalid_nearest_configuration_does_not_load_parent_project(tmp_path, framework_checkout):
    outer = tmp_path / "outer"
    connect_project(outer, framework_checkout)
    inner = outer / "inner"
    connect_project(inner, framework_checkout)
    (inner / ".agents/ergo.yaml").write_text("invalid: true\n", encoding="utf-8")

    result = run_hook(inner)

    assert result.returncode != 0
    assert result.stdout == ""
    assert str(inner / ".agents/ergo.yaml") in result.stderr
