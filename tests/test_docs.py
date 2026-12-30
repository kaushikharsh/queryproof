"""The Documentation page names real code."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_every_function_named_in_the_animation_exists():
    named = re.findall(r'code: "(\S+\.py) (\w+)"', (ROOT / "web/src/docs/Journey.tsx").read_text())
    assert len(named) > 20
    for file, function in named:
        tree = ast.parse((ROOT / file).read_text())
        assert function in {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}, f"{function} in {file}"
