import os
from pathlib import Path
import shlex
import subprocess
import sys

import pytest


JOHNNY = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ".agents").mkdir()
    (tmp_path / "nested").mkdir()
    (tmp_path / ".agents/johnny.yaml").write_text(
        "modules: [../caller, ../shared-tools]\n", encoding="utf-8",
    )
    caller = tmp_path / "caller"
    (caller / "src/caller").mkdir(parents=True)
    (caller / "src/caller/__init__.py").touch()
    (caller / "module.yaml").write_text(
        "dependencies: [shared-tools]\ncommands: {greet: greet.py}\n", encoding="utf-8",
    )
    (caller / "src/caller/greet.py").write_text(
        "import sys\nfrom shared_tools.greeting import greet\nprint(greet(sys.argv[1:]))\n",
        encoding="utf-8",
    )
    shared = tmp_path / "shared-tools"
    (shared / "src/shared_tools").mkdir(parents=True)
    (shared / "src/shared_tools/__init__.py").touch()
    (shared / "module.yaml").write_text("dependencies: []\n", encoding="utf-8")
    (shared / "src/shared_tools/greeting.py").write_text(
        "def greet(args):\n    return '|'.join(args)\n", encoding="utf-8",
    )
    return tmp_path


def run_johnny(project, *args, overrides=None):
    env = {name: value for name, value in os.environ.items() if not name.startswith("JOHNNY_")}
    env.update(overrides or {})
    return subprocess.run(
        [sys.executable, JOHNNY / "src", *args], cwd=project / "nested", env=env,
        capture_output=True, text=True, timeout=10,
    )


@pytest.mark.parametrize("command", ["caller:greet", "greet"])
@pytest.mark.parametrize("dependency_has_manifest", [True, False])
def test_command_imports_from_connected_dependency_and_receives_arguments(project, command, dependency_has_manifest):
    if not dependency_has_manifest:
        (project / "shared-tools/module.yaml").unlink()
    result = run_johnny(project, command, "two words", "--", "-flag", "")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "two words|--|-flag|\n"


def test_command_executes_manifest_file_when_a_package_has_the_same_name(project):
    package = project / "caller/src/caller/greet"
    package.mkdir()
    (package / "__init__.py").write_text("print('other package')\n", encoding="utf-8")
    (package / "__main__.py").write_text("print('other script')\n", encoding="utf-8")

    result = run_johnny(project, "greet", "declared", "script")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "declared|script\n"


def test_command_filename_with_hyphen_supports_relative_import(project):
    (project / "caller/module.yaml").write_text("commands: {load: tools/load-v2.py}\n", encoding="utf-8")
    package = project / "caller/src/caller/tools"
    package.mkdir()
    (package / "__init__.py").touch()
    (package / "helpers.py").write_text("def load():\n    return 'loaded'\n", encoding="utf-8")
    (package / "load-v2.py").write_text(
        "from .helpers import load\nif __name__ == '__main__':\n    print(load())\n", encoding="utf-8",
    )

    result = run_johnny(project, "load")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "loaded\n"


def test_session_start_is_a_short_command_name(project):
    (project / "caller/module.yaml").write_text(
        "dependencies: [shared-tools]\ncommands: {session-start: greet.py}\n", encoding="utf-8",
    )

    result = run_johnny(project, "session-start", "module", "command")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "module|command\n"


@pytest.mark.parametrize(("declaration", "script_path"), [
    pytest.param("say-greeting:", "say_greeting.py", id="omitted-path"),
    pytest.param("say-greeting: null", "say_greeting.py", id="null-path"),
    pytest.param("say-greeting: say_greeting.py", "say_greeting.py", id="explicit-default-path"),
    pytest.param("say-greeting: tools/custom.py", "tools/custom.py", id="custom-path"),
    pytest.param("say-greeting: tools.v2/custom.py", "tools.v2/custom.py", id="standalone-in-dotted-directory"),
])
@pytest.mark.parametrize("command", ["caller:say-greeting", "say-greeting"])
def test_declared_command_uses_default_or_explicit_path(project, declaration, script_path, command):
    (project / "caller/module.yaml").write_text(
        f"dependencies: [shared-tools]\ncommands:\n  {declaration}\n", encoding="utf-8",
    )
    script = project / "caller/src/caller" / script_path
    script.parent.mkdir(exist_ok=True)
    (project / "caller/src/caller/greet.py").rename(script)

    result = run_johnny(project, command, "two words", "")

    assert result.returncode == 0, result.stderr
    assert result.stdout == "two words|\n"


@pytest.mark.parametrize("has_manifest", [True, False])
def test_script_without_command_declaration_cannot_be_invoked(project, has_manifest):
    manifest = project / "caller/module.yaml"
    if has_manifest:
        manifest.write_text("dependencies: [shared-tools]\n", encoding="utf-8")
    else:
        manifest.unlink()

    result = run_johnny(project, "caller:greet")

    assert result.returncode != 0
    assert result.stdout == ""
    assert "Неизвестная команда" in result.stderr


def test_ambiguous_command_lists_qualified_names(project):
    (project / "shared-tools/module.yaml").write_text(
        "dependencies: []\ncommands: {greet: greeting.py}\n", encoding="utf-8",
    )
    result = run_johnny(project, "greet")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "caller:greet" in result.stderr
    assert "shared-tools:greet" in result.stderr


def test_unconnected_dependency_is_reported_before_executing_command(project):
    (project / ".agents/johnny.yaml").write_text("modules: [../caller]\n", encoding="utf-8")
    result = run_johnny(project, "caller:greet")
    assert result.returncode != 0
    assert result.stdout == ""
    assert "shared-tools" in result.stderr
    assert "Traceback" not in result.stderr


def test_standalone_command_uses_configuration_of_explicit_project_root(project):
    config = project / ".agents/johnny.yaml"
    config.rename(config.with_name("custom.yaml"))
    config.write_text("modules: []\n", encoding="utf-8")
    outer = project / "nested"
    (outer / "nested").mkdir()

    result = run_johnny(
        outer, "caller:greet", "hello",
        overrides={"JOHNNY_PROJECT_ROOT": "../..", "JOHNNY_CONFIG_PATH": ".agents/custom.yaml"},
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "hello\n"


def test_command_from_session_context_uses_selected_project_and_configuration(project):
    custom_config = project / "config with 'quotes'.yaml"
    custom_config.write_text("modules: [caller, shared-tools]\n", encoding="utf-8")
    for module in ("caller", "shared-tools"):
        entrypoint = project / module / "src/entrypoint.md"
        entrypoint.parent.mkdir(exist_ok=True)
        entrypoint.write_text("Контекст модуля", encoding="utf-8")
    (project / "caller/src/caller/greet.py").write_text(
        "import os, sys\nprint(os.environ['JOHNNY_PROJECT_ROOT'])\nsys.exit(17)\n", encoding="utf-8",
    )
    install = [
        sys.executable, JOHNNY / "install_runner.py",
        "--johnny-root", JOHNNY, "--config", custom_config.name,
    ]
    subprocess.run(install, cwd=project, check=True)
    project = project.rename(project.with_name(project.name + " moved 'checkout'"))
    subprocess.run(install, cwd=project, check=True)
    runner = project / ".agents/bin/johnny"
    assert f"export JOHNNY_PROJECT_ROOT={shlex.quote(str(project))}" in runner.read_text().splitlines()
    start = [runner, "johnny:session-start"]
    context = subprocess.run(start, cwd=project.parent, capture_output=True, text=True, check=True).stdout
    invocation = next(line for line in context.splitlines() if line.endswith(" модуль:команда"))
    result = subprocess.run(
        ["bash", "-c", invocation.replace("модуль:команда", "caller:greet")],
        cwd=project.parent, capture_output=True, text=True,
    )
    assert result.returncode == 17, result.stderr
    assert result.stdout.strip() == str(project)
