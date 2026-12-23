# Fixed and non-progression locations must be in the seed.
# Runs without an Archipelago install. The world raises OptionError from
# generate_early, after any tracker slot data, using the pure helper in data.py
# that these tests cover.

from __future__ import annotations

import importlib.machinery
import itertools
import sys
import types
import unittest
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

from alundra.data import GAME_DATA, disabled_option_name


def _source(source_id: int):
    return GAME_DATA.source_by_id[source_id]


class DisabledOptionNameTests(unittest.TestCase):
    def test_dream_chests_need_dreamsanity(self) -> None:
        for source_id in range(314, 355):
            source = _source(source_id)
            for shopsanity in (False, True):
                self.assertEqual(
                    disabled_option_name(source, shopsanity, False), "DreamSanity",
                    (source.pretty_name, shopsanity),
                )
                self.assertIsNone(disabled_option_name(source, shopsanity, True), source.pretty_name)

    def test_dream_keys_need_dreamsanity(self) -> None:
        for source_id in range(355, 367):
            source = _source(source_id)
            self.assertEqual(disabled_option_name(source, True, False), "DreamSanity", source.pretty_name)
            self.assertIsNone(disabled_option_name(source, False, True), source.pretty_name)

    def test_unique_shelves_need_shopsanity(self) -> None:
        for source_id in range(367, 374):
            source = _source(source_id)
            for dreamsanity in (False, True):
                self.assertEqual(
                    disabled_option_name(source, False, dreamsanity), "ShopSanity",
                    (source.pretty_name, dreamsanity),
                )
                self.assertIsNone(disabled_option_name(source, True, dreamsanity), source.pretty_name)

    def test_ordinary_sources_and_dungeon_keys_are_always_in(self) -> None:
        ordinary = [
            source for source in (*GAME_DATA.sources, *GAME_DATA.vanilla_checks)
            if not source.shopsanity and not source.dreamsanity
        ]
        self.assertGreater(len(ordinary), 250)
        for source in ordinary:
            for shopsanity, dreamsanity in itertools.product((False, True), repeat=2):
                self.assertIsNone(
                    disabled_option_name(source, shopsanity, dreamsanity),
                    (source.pretty_name, shopsanity, dreamsanity),
                )


if __name__ == "__main__":
    unittest.main()
