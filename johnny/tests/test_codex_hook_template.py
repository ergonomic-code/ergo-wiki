import json
import os
from pathlib import Path
import shutil
import subprocess
import tomllib
import sys

import pytest


JOHNNY = Path(__file__).resolve().parents[1]


@pytest.fixture
def johnny_checkout(tmp_path):
    checkout = tmp_path / "shared checkout" / "johnny"
    installed_src = checkout / "src"
    shutil.copytree(JOHNNY / "src", installed_src, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(JOHNNY / "templates", installed_src.parent / "templates")
    shutil.copytree(JOHNNY / "docs", checkout / "docs")
    shutil.copytree(JOHNNY / "agent-context", checkout / "agent-context")
    module = checkout.parent / "modules/sample"
    (module / "src").mkdir(parents=True)
    (module / "src/entrypoint.md").write_text("HOOK_CONTEXT\n", encoding="utf-8")
    return checkout


def install_runner(project, checkout_path, config=".agents/johnny.yaml"):
    subprocess.run(
        [sys.executable, str(JOHNNY / "install_runner.py"), "--project-root", str(project),
         "--johnny-root", str(checkout_path), "--config", str(config)],
        check=True,
    )


def connect_project(project, checkout, checkout_path=".agents/johnny"):
    (project / ".agents").mkdir(parents=True)
    install_runner(project, checkout_path)
    (project / checkout_path).symlink_to(checkout, target_is_directory=True)
    (project / ".agents/johnny.yaml").write_text(
        json.dumps({"modules": [str(checkout.parent / "modules/sample")]}),
        encoding="utf-8",
    )


def run_hook(cwd, overrides=None):
    template = JOHNNY / "templates/codex-hooks.toml.template"
    hook = tomllib.loads(template.read_text(encoding="utf-8"))
    handler = hook["hooks"]["SessionStart"][0]["hooks"][0]
    assert handler["additionalContextLimit"] == 0
    command = handler["command"]
    env = {key: value for key, value in os.environ.items() if key not in {
        "JOHNNY_PROJECT_ROOT", "JOHNNY_ROOT", "JOHNNY_CONFIG_PATH",
    }}
    env.update(overrides or {})
    return subprocess.run(
        ["bash", "-c", command], cwd=cwd, env=env,
        input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(cwd)}),
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.parametrize("checkout_path", [".agents/johnny", ".agents/johnny '$HOME `false`"])
@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("with_git", [False, True])
def test_hook_loads_project_from_root_or_nested_directory(
    tmp_path, johnny_checkout, checkout_path, nested, with_git,
):
    project = tmp_path / "target project '$HOME `false`"
    connect_project(project, johnny_checkout, checkout_path)
    if with_git:
        subprocess.run(["git", "init", "-q", str(project)], check=True)
    cwd = project / "nested/deeper" if nested else project
    cwd.mkdir(parents=True, exist_ok=True)

    overrides = {} if with_git else {"JOHNNY_PROJECT_ROOT": str(project)}
    result = run_hook(cwd, overrides=overrides)

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert str(johnny_checkout.parent / "modules/sample/src/entrypoint.md") in result.stdout
    assert result.stdout.count(f"project_root: {project.resolve()}\n") == 1
    assert result.stdout.count(f"johnny_root: {johnny_checkout.resolve()}\n") == 1
    assert result.stdout.count(f"config_path: {(project / '.agents/johnny.yaml').resolve()}\n") == 1


@pytest.mark.parametrize("explicit_root", [False, True])
def test_explicit_project_root_overrides_git_root(tmp_path, johnny_checkout, explicit_root):
    outer = tmp_path / "outer"
    connect_project(outer, johnny_checkout)
    (outer / ".agents/johnny.yaml").write_text("modules: []\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    inner = outer / "inner"
    connect_project(inner, johnny_checkout)
    nested = inner / "nested"
    nested.mkdir()

    overrides = {"JOHNNY_PROJECT_ROOT": str(inner)} if explicit_root else {}
    result = run_hook(nested, overrides=overrides)

    assert result.returncode == 0, result.stderr
    assert ("HOOK_CONTEXT" in result.stdout) == explicit_root
    if explicit_root:
        assert f"project_root: {inner.resolve()}\n" in result.stdout


def test_missing_configuration_at_git_root_does_not_load_nested_project(tmp_path, johnny_checkout):
    outer = tmp_path / "outer"
    connect_project(outer, johnny_checkout)
    (outer / ".agents/johnny.yaml").unlink()
    subprocess.run(["git", "init", "-q", str(outer)], check=True)
    inner = outer / "inner"
    connect_project(inner, johnny_checkout)

    result = run_hook(inner)

    assert result.returncode != 0
    assert result.stdout == ""
    assert str(outer / ".agents/johnny.yaml") in result.stderr


@pytest.mark.parametrize("with_config", [False, True])
def test_project_root_is_not_inferred_from_configuration(tmp_path, johnny_checkout, with_config):
    project = tmp_path / "target"
    connect_project(project, johnny_checkout)
    if not with_config:
        (project / ".agents/johnny.yaml").unlink()
    nested = project / "nested"
    nested.mkdir()

    result = run_hook(nested)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "JOHNNY_PROJECT_ROOT" in result.stderr


def test_configuration_symlink_preserves_target_project_root(tmp_path, johnny_checkout):
    project = tmp_path / "target"
    connect_project(project, johnny_checkout)
    shared_config = johnny_checkout.parent / "johnny.yaml"
    shared_config.write_text(json.dumps({"modules": ["modules/sample"]}))
    config = project / ".agents/johnny.yaml"
    config.unlink()
    config.symlink_to(shared_config)

    result = run_hook(project, overrides={"JOHNNY_PROJECT_ROOT": str(project)})

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"config_path: {shared_config.resolve()}\n" in result.stdout


def test_hook_reads_new_configuration_after_a_symlink_is_retargeted(tmp_path, johnny_checkout):
    project = tmp_path / "target"
    connect_project(project, johnny_checkout)
    first_config = project / "empty.yaml"
    first_config.write_text("modules: []\n", encoding="utf-8")
    second_config = johnny_checkout.parent / "johnny.yaml"
    second_config.write_text("modules: [modules/sample]\n", encoding="utf-8")
    config = project / ".agents/johnny.yaml"
    config.unlink()
    config.symlink_to(first_config)
    install_runner(project, ".agents/johnny")
    overrides = {"JOHNNY_PROJECT_ROOT": str(project)}

    before = run_hook(project, overrides=overrides)
    config.unlink()
    config.symlink_to(second_config)
    after = run_hook(project, overrides=overrides)

    assert before.returncode == 0, before.stderr
    assert "HOOK_CONTEXT" not in before.stdout
    assert after.returncode == 0, after.stderr
    assert "HOOK_CONTEXT" in after.stdout
    assert f"config_path: {second_config}\n" in after.stdout


def test_hook_uses_new_johnny_checkout_after_a_symlink_is_retargeted(tmp_path, johnny_checkout):
    project = tmp_path / "target"
    connect_project(project, johnny_checkout)
    install_runner(project, ".agents/johnny")
    second_checkout = tmp_path / "updated Johnny"
    shutil.copytree(johnny_checkout, second_checkout)
    protocol = second_checkout / "agent-context/context-protocol.md"
    protocol.write_text("UPDATED_JOHNNY\n", encoding="utf-8")
    checkout_link = project / ".agents/johnny"
    checkout_link.unlink()
    checkout_link.symlink_to(second_checkout, target_is_directory=True)

    result = run_hook(project, overrides={"JOHNNY_PROJECT_ROOT": str(project)})

    assert result.returncode == 0, result.stderr
    assert result.stdout == "UPDATED_JOHNNY"


def test_invalid_configuration_of_explicit_project_does_not_load_parent_project(tmp_path, johnny_checkout):
    outer = tmp_path / "outer"
    connect_project(outer, johnny_checkout)
    inner = outer / "inner"
    connect_project(inner, johnny_checkout)
    (inner / ".agents/johnny.yaml").write_text("modules: null\n", encoding="utf-8")

    result = run_hook(inner, overrides={"JOHNNY_PROJECT_ROOT": str(inner)})

    assert result.returncode != 0
    assert result.stdout == ""
    assert str(inner / ".agents/johnny.yaml") in result.stderr


@pytest.mark.parametrize("relative_paths", [False, True])
def test_hook_accepts_explicit_paths_without_standard_project_layout(tmp_path, johnny_checkout, relative_paths):
    project = tmp_path / "project '$HOME `false`"
    project.mkdir()
    config = tmp_path / "custom '$HOME `false`.yaml"
    kb = tmp_path / "independent kb"
    kb.mkdir()
    config.write_text(json.dumps({
        "modules": [str(johnny_checkout.parent / "modules/sample")],
        "context_roots": {"reference": "independent kb"},
    }), encoding="utf-8")
    install_runner(
        project, os.path.relpath(johnny_checkout, project) if relative_paths else johnny_checkout,
        os.path.relpath(config, project) if relative_paths else config,
    )
    result = run_hook(tmp_path, overrides={"JOHNNY_PROJECT_ROOT": os.path.relpath(project, tmp_path)})

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"johnny_root: {johnny_checkout.resolve()}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout
    assert f"context_root.reference: {kb.resolve()}\n" in result.stdout


def test_hook_uses_explicit_configuration_at_discovered_git_root(tmp_path, johnny_checkout):
    project = tmp_path / "target"
    connect_project(project, johnny_checkout)
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    config = project / "custom.yaml"
    config.write_text(json.dumps({"modules": [str(johnny_checkout.parent / "modules/sample")]}))
    (project / ".agents/johnny.yaml").write_text("invalid: default must not be read\n")
    nested = project / "nested"
    nested.mkdir()

    install_runner(project, ".agents/johnny", "custom.yaml")
    result = run_hook(nested)

    assert result.returncode == 0, result.stderr
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout
    assert "HOOK_CONTEXT" in result.stdout
