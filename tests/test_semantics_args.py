"""ft.Semantics takes its content by name only: its first positional argument is the tooltip.

A control passed positionally becomes the tooltip, the Semantics is left with no content, and the client draws a
grey box in its place (the TAK users heard on the network looked like that on the map). Read from the source, so
it needs no Flet.
"""

import ast
import pathlib
import unittest

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"


def positional_semantics(path: pathlib.Path) -> list[int]:
    """The lines where ft.Semantics(...) is called with a positional argument."""
    lines = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), str(path))):
        if isinstance(node, ast.Call) and node.args:
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
            if name == "Semantics":
                lines.append(node.lineno)
    return lines


class SemanticsArgsTest(unittest.TestCase):
    def test_content_always_by_name(self):
        found = [f"{path.relative_to(SRC)}:{line}" for path in sorted(SRC.rglob("*.py"))
                 for line in positional_semantics(path)]
        self.assertEqual(found, [], "ft.Semantics(...) with a positional argument (it is the tooltip): "
                                    "pass content=... by name")

    def test_the_check_sees_the_mistake(self):
        bad = pathlib.Path(__file__).with_name("_semantics_bad_example.py")
        try:
            bad.write_text("import flet as ft\nx = ft.Semantics(ft.Text('a'), label='b')\n"
                           "y = ft.Semantics(content=ft.Text('a'), label='b')\n", encoding="utf-8")
            self.assertEqual(positional_semantics(bad), [2])
        finally:
            bad.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
