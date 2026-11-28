import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


JOHNNY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(JOHNNY / "src"))


@pytest.fixture
def installation(tmp_path):
    distribution = tmp_path / "shared checkout" / "johnny"
    installed_src = distribution.parent / "johnny/src"
    shutil.copytree(JOHNNY / "src", installed_src, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(JOHNNY / "templates", installed_src.parent / "templates")
    shutil.copytree(JOHNNY / "docs", distribution / "docs")
    shutil.copytree(JOHNNY / "agent-context", distribution / "agent-context")
    (distribution / "modules").mkdir(parents=True)
    project = tmp_path / "target project"
    (project / ".agents").mkdir(parents=True)
    (project / ".agents" / "johnny").symlink_to(installed_src.parent, target_is_directory=True)
    (project / ".agents" / "modules").symlink_to(distribution / "modules", target_is_directory=True)
    return distribution, project


def add_module(distribution, name, content):
    module = distribution / "modules" / name
    (module / "src").mkdir(parents=True)
    (module / "src/entrypoint.md").write_text(content, encoding="utf-8")
    (module / "module.yaml").write_text("dependencies: []\n", encoding="utf-8")
    return module


def run_hook(project, config):
    config_path = project / ".agents" / "johnny.yaml"
    config_path.write_text(config, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(project / ".agents/johnny/src"), "johnny:session-start",
         "--config", str(config_path), "--runner", project / ".agents/bin/johnny", "--project-root", str(project)],
        cwd=project.parent,
        capture_output=True, text=True,
    )


@pytest.mark.parametrize("base_has_manifest", [True, False])
def test_selected_entrypoints_load_through_symlink_without_executing_modules(installation, base_has_manifest):
    distribution, project = installation
    base_text = "# Основа\n\nПрочитай docs/rules.md.\n"
    process_text = "# Процесс\n\nЗапусти scripts/context.py со стартовым промптом.\n"
    base = add_module(distribution, "base", base_text)
    if not base_has_manifest:
        (base / "module.yaml").unlink()
    process = add_module(distribution, "process", process_text)
    (process / "module.yaml").write_text("dependencies: [base]\n", encoding="utf-8")
    (process / "src/scripts").mkdir()
    (process / "src/scripts/context.py").write_text("raise RuntimeError('must not run')\n")
    add_module(distribution, "unused", "UNSELECTED_CONTEXT")

    result = run_hook(project, "modules: [modules/process, modules/base]\n")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    for module, content in ((process, process_text), (base, base_text)):
        assert (
            f"---\n\nНачало модуля: {module.name}\nИсточник: {module / 'src/entrypoint.md'}\n\n"
            f"{content}\n\nКонец модуля: {module.name}"
        ) in result.stdout
    assert result.stdout.count(f"project_root: {project.resolve()}\n") == 1
    assert result.stdout.count(f"johnny_root: {distribution.parent / 'johnny'}\n") == 1
    assert result.stdout.count(f"config_path: {(project / '.agents/johnny.yaml').resolve()}\n") == 1
    assert str(base / "src/entrypoint.md") in result.stdout
    assert str(process / "src/entrypoint.md") in result.stdout
    assert result.stdout.index(process_text) < result.stdout.index(base_text)
    assert "UNSELECTED_CONTEXT" not in result.stdout
    assert "dependencies:" not in result.stdout


@pytest.mark.parametrize("broken", ["missing", "empty", "directory", "invalid-utf8"])
def test_later_entrypoint_failure_leaves_stdout_empty(installation, broken):
    distribution, project = installation
    add_module(distribution, "good", "MUST_NOT_LEAK")
    bad = add_module(distribution, "broken", "temporary") / "src/entrypoint.md"
    if broken == "missing":
        bad.unlink()
    elif broken == "empty":
        bad.write_text(" \n")
    elif broken == "directory":
        bad.unlink()
        bad.mkdir()
    else:
        bad.write_bytes(b"\xff")

    result = run_hook(project, "modules: [modules/good, modules/broken]\n")

    assert result.returncode != 0
    assert result.stdout == ""
    assert "broken" in result.stderr
    assert str(bad) in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("config", [
    "", "[]", "modules: [", "modules: null", "modules: base",
    'modules: [" "]', "modules: [false]",
    "modules: [base, base]",
])
def test_invalid_configuration_produces_no_context(installation, config):
    _, project = installation
    result = run_hook(project, config)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "johnny.yaml" in result.stderr
    assert "Traceback" not in result.stderr


def test_unknown_configuration_fields_do_not_change_context(installation):
    _, project = installation
    expected = run_hook(project, "{}")
    result = run_hook(project, "settings: {theme: dark}")
    assert expected.returncode == result.returncode == 0
    assert result.stdout == expected.stdout


@pytest.mark.parametrize("config", [
    "modules: []\ncontext_roots: {reference: ..}",
    "context_roots: {reference: ..}",
])
def test_empty_selection_includes_protocol_and_configured_paths(installation, config):
    distribution, project = installation
    add_module(distribution, "unused", "UNSELECTED_CONTEXT")

    result = run_hook(project, config)

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "Относительные пути в каждом материале разрешай относительно файла, в котором они указаны." in result.stdout
    assert f"({distribution}/docs/johnny.md#именованные-корни)" in result.stdout
    lines = result.stdout.splitlines()
    assert f"project_root: {project.resolve()}" in lines
    assert f"johnny_root: {distribution.parent / 'johnny'}" in lines
    assert f"config_path: {(project / '.agents/johnny.yaml').resolve()}" in lines
    assert f"context_root.reference: {project.resolve()}" in lines
    assert "## Инструкции модулей" not in lines
    assert "Начало модуля:" not in result.stdout
    assert "UNSELECTED_CONTEXT" not in result.stdout


def test_loader_does_not_resolve_dependencies_or_read_manifests(installation):
    distribution, project = installation
    module = add_module(distribution, "selected", "SELECTED_CONTEXT")
    (module / "module.yaml").write_text("dependencies: [absent]\n", encoding="utf-8")
    result = run_hook(project, "modules: [modules/selected]")
    assert result.returncode == 0, result.stderr
    assert "SELECTED_CONTEXT" in result.stdout
    assert "absent" not in result.stdout


def test_large_entrypoint_is_returned_completely(installation):
    distribution, project = installation
    content = "# Большой контекст\n" + "Правило.\n" * 10000 + "END_OF_CONTEXT\n"
    add_module(distribution, "large", content)
    result = run_hook(project, "modules: [modules/large]")
    assert result.returncode == 0, result.stderr
    assert content in result.stdout


@pytest.mark.parametrize("path_kind", ["absolute", "relative", "symlink"])
def test_module_outside_project_and_johnny_checkout_is_loaded(installation, tmp_path, path_kind):
    _, project = installation
    external = tmp_path / "external modules" / "example"
    (external / "src").mkdir(parents=True)
    entrypoint = external / "src/entrypoint.md"
    entrypoint.write_text("EXTERNAL_CONTEXT\n", encoding="utf-8")
    if path_kind == "absolute":
        module_path = str(external)
    elif path_kind == "relative":
        module_path = os.path.relpath(external, project / ".agents")
    else:
        alias = project / ".agents" / "external-link"
        alias.symlink_to(external, target_is_directory=True)
        module_path = alias.name

    result = run_hook(project, json.dumps({"modules": [module_path]}))

    assert result.returncode == 0, result.stderr
    assert "EXTERNAL_CONTEXT" in result.stdout
    assert str(entrypoint) in result.stdout


def test_aliases_of_same_module_are_rejected_without_partial_context(installation):
    distribution, project = installation
    module = add_module(distribution, "base", "MUST_NOT_LEAK")
    (project / ".agents" / "alias").symlink_to(module, target_is_directory=True)

    result = run_hook(project, json.dumps({"modules": [str(module), "alias"]}))

    assert result.returncode != 0
    assert result.stdout == ""
    assert "johnny.yaml" in result.stderr


@pytest.mark.parametrize("path_kind", ["absolute", "relative", "symlink"])
def test_context_root_is_announced_without_rewriting_materials(installation, path_kind):
    distribution, project = installation
    kb = distribution.parent / "kb"
    kb.mkdir()
    article = kb / "article.adoc"
    article.write_text("NESTED_CONTENT_NOT_LOADED", encoding="utf-8")
    content = "Прочитай reference:article.adoc.\n"
    module = add_module(distribution, "core", content)
    if path_kind == "absolute":
        root_path = str(kb)
    elif path_kind == "relative":
        root_path = os.path.relpath(kb, project / ".agents")
    else:
        (project / ".agents" / "kb-link").symlink_to(kb, target_is_directory=True)
        root_path = "kb-link"

    result = run_hook(project, json.dumps({
        "modules": [str(module)], "context_roots": {"reference": root_path},
    }))

    assert result.returncode == 0, result.stderr
    assert f"context_root.reference: {kb.resolve()}" in result.stdout
    assert content in result.stdout
    assert "NESTED_CONTENT_NOT_LOADED" not in result.stdout
    assert (module / "src/entrypoint.md").read_text() == content


@pytest.mark.parametrize("roots", [
    None, [], {"Bad": "."}, {"reference": ""}, {"reference": False},
    {"reference": "missing"}, {"reference": "johnny.yaml"},
])
def test_invalid_context_roots_fail_without_partial_output(installation, roots):
    distribution, project = installation
    module = add_module(distribution, "core", "MUST_NOT_LEAK")
    result = run_hook(project, json.dumps({
        "modules": [str(module)], "context_roots": roots,
    }))
    assert result.returncode != 0
    assert result.stdout == ""
    assert "johnny.yaml" in result.stderr


def test_context_roots_are_relative_to_resolved_configuration(installation):
    distribution, project = installation
    module = add_module(distribution, "core", "CONTEXT")
    config = distribution.parent / "johnny.yaml"
    config.write_text(json.dumps({
        "modules": [str(module)], "context_roots": {"shared": "."},
    }), encoding="utf-8")
    alias = project / ".agents" / "johnny.yaml"
    alias.symlink_to(config)

    result = subprocess.run(
        [sys.executable, str(JOHNNY / "src"), "johnny:session-start", "--config", str(alias), "--runner", project / ".agents/bin/johnny", "--project-root", str(project)],
        cwd=project.parent, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr
    assert f"context_root.shared: {distribution.parent.resolve()}" in result.stdout
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout


def test_default_paths_are_based_on_project_root_from_another_working_directory(installation):
    distribution, project = installation
    module = add_module(distribution, "core", "CONTEXT")
    config = project / ".agents/johnny.yaml"
    config.write_text(json.dumps({"modules": [str(module)]}), encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(JOHNNY / "src"), "johnny:session-start", "--runner", project / ".agents/bin/johnny", "--project-root", str(project)],
        cwd=project.parent, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"johnny_root: {distribution.parent / 'johnny'}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout
    assert "CONTEXT" in result.stdout
    assert "context_root.reference:" not in result.stdout


@pytest.mark.parametrize("relative_paths", [False, True])
def test_explicit_paths_override_defaults_without_relocating_named_roots(installation, tmp_path, relative_paths):
    distribution, project = installation
    module = add_module(distribution, "core", "CONTEXT")
    external = tmp_path / "external settings"
    kb = external / "independent kb"
    kb.mkdir(parents=True)
    config = external / "custom.yaml"
    config.write_text(json.dumps({
        "modules": [str(module)], "context_roots": {"reference": "independent kb"},
    }), encoding="utf-8")
    (project / ".agents/johnny.yaml").write_text("invalid: default must not be read\n")
    checkout_path = distribution.parent / "johnny"
    config_arg = os.path.relpath(config, project) if relative_paths else str(config)
    checkout_arg = os.path.relpath(checkout_path, project) if relative_paths else str(checkout_path)

    result = subprocess.run(
        [sys.executable, str(JOHNNY / "src"), "johnny:session-start", "--runner", project / ".agents/bin/johnny", "--project-root", str(project),
         "--config", config_arg, "--johnny-root", checkout_arg],
        cwd=tmp_path, capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr
    assert f"project_root: {project.resolve()}\n" in result.stdout
    assert f"johnny_root: {checkout_path.resolve()}\n" in result.stdout
    assert f"config_path: {config.resolve()}\n" in result.stdout
    assert f"context_root.reference: {kb.resolve()}\n" in result.stdout
    assert "CONTEXT" in result.stdout


def test_missing_explicit_configuration_does_not_fall_back_to_default(installation):
    distribution, project = installation
    module = add_module(distribution, "core", "MUST_NOT_LEAK")
    (project / ".agents/johnny.yaml").write_text(json.dumps({"modules": [str(module)]}))

    result = subprocess.run(
        [sys.executable, str(JOHNNY / "src"), "johnny:session-start", "--runner", project / ".agents/bin/johnny", "--project-root", str(project),
         "--config", "missing.yaml"],
        cwd=project.parent, capture_output=True, text=True,
    )

    assert result.returncode != 0
    assert result.stdout == ""
    assert str(project / "missing.yaml") in result.stderr



def test_configuration_is_read_once(installation, monkeypatch):
    from johnny_core.project_conf import configuration
    from johnny_core.loader.session_start import load_context

    distribution, project = installation
    module = add_module(distribution, "core", "CONTEXT")
    config = project / ".agents/johnny.yaml"
    config.write_text(json.dumps({
        "modules": [str(module)], "context_roots": {"shared": "."},
    }), encoding="utf-8")
    original_read_text = configuration.read_text
    reads = []

    def record_read(path):
        reads.append(path)
        return original_read_text(path)

    monkeypatch.setattr(configuration, "read_text", record_read)
    context = load_context(project, runner=project / ".agents/bin/johnny")

    assert reads == [config.resolve()]
    assert "CONTEXT" in context
    assert f"context_root.shared: {config.parent.resolve()}" in context


@pytest.mark.parametrize("roots_config", [{}, {"context_roots": {}}])
def test_named_root_rule_precedes_modules_without_configured_roots(installation, roots_config):
    distribution, project = installation
    content = "Прочитай reference:guides/style.md."
    module = add_module(distribution, "core", content)

    result = run_hook(project, json.dumps({"modules": [str(module)], **roots_config}))

    assert result.returncode == 0, result.stderr
    protocol, entrypoint = result.stdout.split("## Инструкции модулей\n\n")
    assert "Если используемый именованный корень не объявлен, сообщи об этом и остановись" in protocol
    assert "---\n\nНачало модуля: core\n" in entrypoint
    assert content in entrypoint


def test_configuration_spec_preserves_declared_paths_without_filesystem_access(tmp_path):
    from johnny_core.project_conf.configuration import parse_project_configuration, ProjectConfigurationSpec

    config = parse_project_configuration(
        "modules: [missing-module]\ncontext_roots: {reference: missing-kb}\n",
        tmp_path / "johnny.yaml",
    )

    assert config == ProjectConfigurationSpec(
        ("missing-module",), (("reference", "missing-kb"),),
    )


@pytest.mark.parametrize("document", [
    "modules: &modules [*modules]",
    "modules: []\ncontext_roots: &roots {reference: *roots}",
])
def test_recursive_yaml_is_rejected_as_invalid_configuration(installation, document):
    _, project = installation
    result = run_hook(project, document)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "johnny.yaml" in result.stderr
    assert "recursion" not in result.stderr.lower()
