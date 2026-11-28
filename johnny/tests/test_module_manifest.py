import json
from pathlib import Path
import sys

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from johnny_core.platform.context_document import ContextError
from johnny_core.modules.manifest import ModuleManifest, read_module_manifest


@pytest.mark.parametrize(("manifest", "expected"), [
    ({}, ()),
    ({"dependencies": []}, ()),
    ({"init": "command"}, ()),
    ({"init": "command", "dependencies": ["base"]}, ("base",)),
    ({"dependencies": ["base", "task-workdir"]}, ("base", "task-workdir")),
])
def test_manifest_exposes_dependencies_to_installer(tmp_path, manifest, expected):
    (tmp_path / "module.yaml").write_text(
        json.dumps(manifest), encoding="utf-8",
    )
    assert read_module_manifest(tmp_path).dependencies == expected


@pytest.mark.parametrize("manifest", [
    "", "null", "[]", "dependencies: [",
    "dependencies: null", "dependencies: [../outside]", "dependencies: [base, base]",
    "commands: null", "commands: {run: ''}", "commands: {run: false}",
    "commands: {run: 42}", "commands: {run: ../outside.py}",
    "commands: {../outside: null}", "commands: {/outside: null}",
])
def test_invalid_manifest_is_rejected(tmp_path, manifest):
    (tmp_path / "module.yaml").write_text(manifest, encoding="utf-8")
    with pytest.raises(ContextError):
        read_module_manifest(tmp_path)


@pytest.mark.parametrize("manifest", [None, "{}"], ids=["missing", "empty-object"])
def test_module_without_manifest_contents_has_no_dependencies_or_commands(tmp_path, manifest):
    if manifest is not None:
        (tmp_path / "module.yaml").write_text(manifest, encoding="utf-8")

    assert read_module_manifest(tmp_path) == ModuleManifest(dependencies=(), commands=())


@pytest.mark.parametrize("manifest", ["directory", "broken-symlink", "invalid-utf8"])
def test_unreadable_manifest_is_not_treated_as_absent(tmp_path, manifest):
    path = tmp_path / "module.yaml"
    if manifest == "directory":
        path.mkdir()
    elif manifest == "broken-symlink":
        path.symlink_to("missing.yaml")
    else:
        path.write_bytes(b"\xff")

    with pytest.raises(ContextError, match="Не удалось прочитать"):
        read_module_manifest(tmp_path)
