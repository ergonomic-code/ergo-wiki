import json
from pathlib import Path
import shlex
import shutil
import subprocess

import pytest


DOT_AGENTS = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("checkout_path, config_path", [
    (".agents/ergo", ".agents/modules.yaml"),
    (".agents/ergo '$HOME `false`", ".agents/selected modules '$HOME.yaml"),
])
def test_rendered_hook_loads_context_from_project_checkout(tmp_path, checkout_path, config_path):
    checkout = tmp_path / "shared checkout"
    framework = checkout / "dot-agents/framework/src"
    framework.mkdir(parents=True)
    for source in (DOT_AGENTS / "framework/src").glob("*.py"):
        shutil.copyfile(source, framework / source.name)
    module = checkout / "dot-agents/modules/sample"
    module.mkdir(parents=True)
    entrypoint = module / "entrypoint.md"
    entrypoint.write_text("HOOK_CONTEXT\n", encoding="utf-8")

    project = tmp_path / "target project"
    (project / ".agents").mkdir(parents=True)
    (project / checkout_path).symlink_to(checkout, target_is_directory=True)
    (project / config_path).write_text(
        json.dumps({"modules": [f"{Path(checkout_path).name}/dot-agents/modules/sample"]}),
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    nested = project / "nested"
    nested.mkdir()

    template = DOT_AGENTS / "installer/templates/codex-hooks.json.template"
    hook = json.loads(template.read_text(encoding="utf-8"))
    handler = hook["hooks"]["SessionStart"][0]["hooks"][0]
    assert handler["additionalContextLimit"] == 0
    for name, path in {
        "session_start_path": f"{checkout_path}/dot-agents/framework/src/session_start.py",
        "config_path": config_path,
    }.items():
        handler["command"] = handler["command"].replace("{{" + name + "}}", shlex.quote(path))
    rendered = json.loads(json.dumps(hook))
    command = rendered["hooks"]["SessionStart"][0]["hooks"][0]["command"]

    result = subprocess.run(
        ["bash", "-c", command], cwd=nested,
        input=json.dumps({"hook_event_name": "SessionStart", "cwd": str(project)}),
        capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "HOOK_CONTEXT" in result.stdout
    assert str(entrypoint) in result.stdout
