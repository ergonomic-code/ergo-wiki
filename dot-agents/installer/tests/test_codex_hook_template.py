import json
import os
from pathlib import Path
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


def run_hook(cwd, checkout_path=".agents/ergo", overrides=None):
    template = DOT_AGENTS / "installer/templates/codex-hooks.toml.template"
    hook = tomllib.loads(template.read_text(encoding="utf-8"))
    handler = hook["hooks"]["SessionStart"][0]["hooks"][0]
    assert handler["additionalContextLimit"] == 0
    command = handler["command"]
    env = {key: value for key, value in os.environ.items() if key not in {
        "ERGO_PROJECT_ROOT", "ERGO_FRAMEWORK_ROOT", "ERGO_CONFIG_PATH",
    }}
    if checkout_path != ".agents/ergo":
        env["ERGO_FRAMEWORK_ROOT"] = checkout_path
    env.update(overrides or {})
    return subprocess.run(
        ["bash", "-c", command], cwd=cwd, env=env,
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

    overrides = {} if with_git else {"ERGO_PROJECT_ROOT": str(project)}
    result = run_hook(cwd, checkout_path, overrides=overrides)

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert str(framework_checkout / "dot-agents/modules/sample/src/entrypoint.md") in result.stdout
    assert result.stdout.count(f"project_root: {project.resolve()}\n") == 1
    assert result.stdout.count(f"framework_root: {framework_checkout.resolve()}\n") == 1
    assert result.stdout.count(f"config_path: {(project / '.agents/ergo.yaml').resolve()}\n") == 1


@pytest.mark.parametrize("explicit_root", [False, True])
def test_explicit_project_root_overrides_git_root(tmp_path, framework_checkout, explicit_root):
    outer = tmp_path / "outer"
    connect_project(outer, framework_checkout)
    (outer / ".agents/ergo.yaml").write_text("modules: []\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    inner = outer / "inner"
    connect_project(inner, framework_checkout)
    nested = inner / "nested"
    nested.mkdir()

    overrides = {"ERGO_PROJECT_ROOT": str(inner)} if explicit_root else {}
    result = run_hook(nested, overrides=overrides)

    assert result.returncode == 0, result.stderr
    assert ("HOOK_CONTEXT" in result.stdout) == explicit_root
    if explicit_root:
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


@pytest.mark.parametrize("with_config", [False, True])
def test_project_root_is_not_inferred_from_configuration(tmp_path, framework_checkout, with_config):
    project = tmp_path / "target"
    connect_project(project, framework_checkout)
    if not with_config:
        (project / ".agents/ergo.yaml").unlink()
    nested = project / "nested"
    nested.mkdir()

    result = run_hook(nested)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "ERGO_PROJECT_ROOT" in result.stderr


def test_configuration_symlink_preserves_target_project_root(tmp_path, framework_checkout):
    project = tmp_path / "target"
    connect_project(project, framework_checkout)
    shared_config = framework_checkout / "ergo.yaml"
    shared_config.write_text(json.dumps({"modules": ["dot-agents/modules/sample"]}))
    config = project / ".agents/ergo.yaml"
    config.unlink()
    config.symlink_to(shared_config)

    result = run_hook(project, overrides={"ERGO_PROJECT_ROOT": str(project)})

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"config_path: {shared_config.resolve()}\n" in result.stdout


def test_invalid_configuration_of_explicit_project_does_not_load_parent_project(tmp_path, framework_checkout):
    outer = tmp_path / "outer"
    connect_project(outer, framework_checkout)
    inner = outer / "inner"
    connect_project(inner, framework_checkout)
    (inner / ".agents/ergo.yaml").write_text("invalid: true\n", encoding="utf-8")

    result = run_hook(inner, overrides={"ERGO_PROJECT_ROOT": str(inner)})

    assert result.returncode != 0
    assert result.stdout == ""
    assert str(inner / ".agents/ergo.yaml") in result.stderr


@pytest.mark.parametrize("relative_paths", [False, True])
def test_hook_accepts_explicit_paths_without_standard_project_layout(tmp_path, framework_checkout, relative_paths):
    project = tmp_path / "project '$HOME `false`"
    project.mkdir()
    config = tmp_path / "custom '$HOME `false`.yaml"
    kb = tmp_path / "independent kb"
    kb.mkdir()
    config.write_text(json.dumps({
        "modules": [str(framework_checkout / "dot-agents/modules/sample")],
        "context_roots": {"ergo-kb": "independent kb"},
    }), encoding="utf-8")
    overrides = {
        "ERGO_PROJECT_ROOT": os.path.relpath(project, tmp_path) if relative_paths else str(project),
        "ERGO_FRAMEWORK_ROOT": os.path.relpath(framework_checkout, project) if relative_paths else str(framework_checkout),
        "ERGO_CONFIG_PATH": os.path.relpath(config, project) if relative_paths else str(config),
    }

    result = run_hook(tmp_path, overrides=overrides)

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"framework_root: {framework_checkout.resolve()}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout
    assert f"context_root.ergo-kb: {kb.resolve()}\n" in result.stdout


def test_hook_uses_explicit_configuration_at_discovered_git_root(tmp_path, framework_checkout):
    project = tmp_path / "target"
    connect_project(project, framework_checkout)
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    config = project / "custom.yaml"
    config.write_text(json.dumps({"modules": [str(framework_checkout / "dot-agents/modules/sample")]}))
    (project / ".agents/ergo.yaml").write_text("invalid: default must not be read\n")
    nested = project / "nested"
    nested.mkdir()

    result = run_hook(nested, overrides={"ERGO_CONFIG_PATH": "custom.yaml"})

    assert result.returncode == 0, result.stderr
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout
    assert "HOOK_CONTEXT" in result.stdout
