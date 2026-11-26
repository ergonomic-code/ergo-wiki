import json
from pathlib import Path
import sys

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from context_document import ContextError
from module_manifest import module_dependencies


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
    assert module_dependencies(tmp_path) == expected


@pytest.mark.parametrize("manifest", [
    "dependencies: null", "dependencies: [../outside]", "dependencies: [base, base]",
])
def test_invalid_manifest_is_rejected(tmp_path, manifest):
    (tmp_path / "module.yaml").write_text(manifest, encoding="utf-8")
    with pytest.raises(ContextError):
        module_dependencies(tmp_path)
