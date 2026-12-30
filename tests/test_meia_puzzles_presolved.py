# meia_puzzles_presolved on vs off. Runs without an Archipelago install.

from __future__ import annotations

import ast
import importlib.machinery
import itertools
import sys
import types
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

# Load the world as a package without running __init__.py, which imports Archipelago.
# importlib.resources.files reads the package spec. The loader is not executed.
_world = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("alundra", str(_world / "__init__.py"))
_package = types.ModuleType("alundra")
_package.__path__ = [str(_world)]
_package.__package__ = "alundra"
_package.__loader__ = _loader
_package.__spec__ = importlib.machinery.ModuleSpec("alundra", _loader, is_package=True)
_package.__spec__.submodule_search_locations = [str(_world)]
sys.modules["alundra"] = _package

from alundra.data import GAME_DATA, ITEM_COUNT, REQUIRED_STARTING_ITEMS, fillable_sources
from alundra.logic import LogicSettings, build_graph, build_item_pool, explore, full_inventory
from alundra.placement import build_placement_document


OPTION = "meia_puzzles_presolved"
OPTION_CLASS = "MeiaPuzzlesPresolved"
KEY = "meiaPuzzlesPresolved"
# The six solved puzzles and the six open hub doors that the randomizer sets.
PRESOLVED_CODES = frozenset(range(0x020B, 0x0211)) | {0x01F4, 0x01F5, 0x01F7, 0x01F9, 0x01FC, 0x0209}


def _tree(filename: str) -> ast.Module:
    # options.py and __init__.py import Archipelago, so read their syntax trees.
    return ast.parse((_world / filename).read_text(encoding="utf-8"))


def _class(tree: ast.Module, name: str) -> ast.ClassDef:
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == name:
            return node
    raise AssertionError(f"{name} is missing")


def _document(settings: LogicSettings) -> dict:
    placements = {
        source.id: (index % (ITEM_COUNT - 1)) + 1
        for index, source in enumerate(fillable_sources(GAME_DATA, settings.shopsanity, settings.dreamsanity))
    }
    return build_placement_document(
        settings, placements, list(REQUIRED_STARTING_ITEMS), player="YourName",
    )


class MeiaPuzzlesPresolvedOptionTests(unittest.TestCase):
    def test_option_is_a_toggle_that_defaults_off(self) -> None:
        option = _class(_tree("options.py"), OPTION_CLASS)
        self.assertEqual([ast.unparse(base) for base in option.bases], ["Toggle"])
        self.assertIn("dreamsanity", ast.get_docstring(option))
        values = {
            ast.unparse(statement.targets[0]): ast.literal_eval(statement.value)
            for statement in option.body if isinstance(statement, ast.Assign)
        }
        self.assertFalse(values["default"])
        self.assertIs(LogicSettings().meia_puzzles_presolved, False)

    def test_option_is_declared_and_grouped_under_patch(self) -> None:
        tree = _tree("options.py")
        declared = {
            ast.unparse(statement.target): ast.unparse(statement.annotation)
            for statement in _class(tree, "AlundraOptions").body if isinstance(statement, ast.AnnAssign)
        }
        self.assertEqual(declared.get(OPTION), OPTION_CLASS)
        groups = [
            ast.literal_eval(node.args[0])
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "OptionGroup"
            and OPTION_CLASS in [ast.unparse(member) for member in node.args[1].elts]
        ]
        self.assertEqual(groups, ["Patch"])

    def test_world_passes_the_option_to_the_settings(self) -> None:
        tree = _tree("__init__.py")
        wired = [
            ast.unparse(keyword.value)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and ast.unparse(node.func) == "LogicSettings"
            for keyword in node.keywords if keyword.arg == OPTION
        ]
        self.assertEqual(wired, [f"bool(options.{OPTION}.value)"])
        presets = [
            ast.literal_eval(value)
            for node in ast.walk(tree) if isinstance(node, ast.Dict)
            for key, value in zip(node.keys, node.values)
            if isinstance(key, ast.Constant) and key.value == OPTION
        ]
        self.assertEqual(presets, [False])


class MeiaPuzzlesPresolvedPlacementTests(unittest.TestCase):
    def test_placement_records_the_option_and_nothing_else_changes(self) -> None:
        for dreamsanity, presolved in itertools.product((False, True), repeat=2):
            with self.subTest(dreamsanity=dreamsanity, presolved=presolved):
                base = LogicSettings(dreamsanity=dreamsanity)
                document = _document(replace(base, meia_puzzles_presolved=presolved))
                self.assertIs(document["gameSettings"].pop(KEY), presolved)
                expected = _document(base)
                self.assertIs(expected["gameSettings"].pop(KEY), False)
                self.assertEqual(document, expected)


class MeiaPuzzlesPresolvedLogicTests(unittest.TestCase):
    def test_graph_and_pool_are_unchanged(self) -> None:
        for dreamsanity, progressive in itertools.product((False, True), repeat=2):
            with self.subTest(dreamsanity=dreamsanity, progressive=progressive):
                off = LogicSettings(
                    dreamsanity=dreamsanity, progressive_items=progressive, restocking_shop_items="randomized",
                )
                on = replace(off, meia_puzzles_presolved=True)
                graph = build_graph(GAME_DATA, on)
                self.assertEqual(graph, build_graph(GAME_DATA, off))
                self.assertEqual(build_item_pool(GAME_DATA, on), build_item_pool(GAME_DATA, off))
                self.assertEqual(
                    explore(graph, full_inventory(graph)),
                    explore(build_graph(GAME_DATA, off), full_inventory(graph)),
                )

    def test_meias_dream_still_needs_the_merman_boots(self) -> None:
        graph = build_graph(GAME_DATA, LogicSettings(
            dreamsanity=True, progressive_items=False, meia_puzzles_presolved=True,
        ))
        owned = Counter(REQUIRED_STARTING_ITEMS)
        self.assertNotIn("meias_dream", explore(graph, owned))
        self.assertIn("meias_dream", explore(graph, owned + Counter(["Merman Boots"])))

    def test_presolved_flags_are_not_checks(self) -> None:
        sources = [*GAME_DATA.sources, *GAME_DATA.vanilla_checks]
        self.assertEqual([s.id for s in sources if s.node_id == "meias_dream"], [334, 335])
        for source in sources:
            self.assertNotIn(source.event_code, PRESOLVED_CODES, source.id)


if __name__ == "__main__":
    unittest.main()
