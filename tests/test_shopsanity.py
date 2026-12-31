# Shopsanity on vs off. Runs without an Archipelago install.

from __future__ import annotations

import importlib.machinery
import sys
import types
import unittest
from pathlib import Path

_world = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("alundra", str(_world / "__init__.py"))
_package = types.ModuleType("alundra")
_package.__path__ = [str(_world)]
_package.__package__ = "alundra"
_package.__loader__ = _loader
_package.__spec__ = importlib.machinery.ModuleSpec("alundra", _loader, is_package=True)
_package.__spec__.submodule_search_locations = [str(_world)]
sys.modules["alundra"] = _package

from alundra.checks import (
    LOCATION_CHECKS,
    MAP_LURVY_SHOP,
    MAP_NAOMI_SHOP,
    SHOP_HINT_ALL,
    SHOP_HINT_NEXT,
    shop_hint_locations,
)
from alundra.data import GAME_DATA, ITEM_COUNT, REQUIRED_STARTING_ITEMS, fillable_sources, shopsanity_sources
from alundra.logic import LogicSettings, build_item_pool
from alundra.placement import build_placement_document, forbid_progression


UNIQUE_IDS = (365, 366, 367, 368, 369, 370, 371)
UNIQUE_NAMES = (
    "Naomi's Shop: Item #1 One-time",
    "Naomi's Shop: Item #2 One-time",
    "Naomi's Shop: Item #3 One-time",
    "Lurvy's Shop: Item #1 One-time",
    "Lurvy's Shop: Item #2 One-time",
    "Lurvy's Shop: Item #3 One-time",
    "Lurvy's Shop: Item #4 One-time",
)


def _purchase_flags(bought: set[int]) -> bytes:
    size = max(check.byte_index for check in LOCATION_CHECKS) + 1
    buf = bytearray(size)
    by_id = {check.location_id: check for check in LOCATION_CHECKS}
    for location_id in bought:
        check = by_id[location_id]
        buf[check.byte_index] |= check.mask
    return bytes(buf)


def _placements(shopsanity: bool) -> dict[int, int]:
    return {
        source.id: (index % (ITEM_COUNT - 1)) + 1
        for index, source in enumerate(GAME_DATA.sources)
        if (shopsanity or not source.shopsanity) and not source.dreamsanity
    }


class ShopsanityOffTests(unittest.TestCase):
    def test_unique_shelves_are_not_fillable(self) -> None:
        fillable = {source.id for source in fillable_sources(GAME_DATA, False)}
        self.assertTrue(set(UNIQUE_IDS).isdisjoint(fillable))
        self.assertEqual(len(fillable), len(GAME_DATA.sources) - 7 - 39)

    def test_pool_does_not_grow(self) -> None:
        off = build_item_pool(GAME_DATA, LogicSettings(restocking_shop_items="randomized"))
        on = build_item_pool(
            GAME_DATA, LogicSettings(shopsanity=True, restocking_shop_items="randomized"),
        )
        self.assertEqual(len(on), len(off) + 7)

    def test_placement_omits_unique_ids_and_records_the_flag(self) -> None:
        document = build_placement_document(
            LogicSettings(shopsanity=False, starting_gold=9999),
            _placements(False),
            [*REQUIRED_STARTING_ITEMS, "Iron Flail"],
            player="YourName",
        )
        self.assertFalse(document["gameSettings"]["shopsanity"])
        self.assertEqual(document["gameSettings"]["startingGold"], 9999)
        self.assertIn("Iron Flail", document["randomizerSettings"]["startingInventory"])
        for location_id in UNIQUE_IDS:
            self.assertNotIn(str(location_id), document["placements"])

    def test_next_hints_are_the_vanilla_offers(self) -> None:
        clear = _purchase_flags(set())
        self.assertEqual(shop_hint_locations(MAP_NAOMI_SHOP, SHOP_HINT_NEXT, clear, 0), [273])
        self.assertEqual(shop_hint_locations(MAP_LURVY_SHOP, SHOP_HINT_NEXT, clear, 0), [266])
        self.assertEqual(shop_hint_locations(MAP_NAOMI_SHOP, SHOP_HINT_ALL, clear, 0), [273])
        self.assertEqual(shop_hint_locations(MAP_LURVY_SHOP, SHOP_HINT_ALL, clear, 0), [266, 267])


class ShopsanityOnTests(unittest.TestCase):
    def test_unique_shelves_are_one_time_checks(self) -> None:
        sources = shopsanity_sources(GAME_DATA)
        self.assertEqual([source.id for source in sources], list(UNIQUE_IDS))
        self.assertEqual([source.pretty_name for source in sources], list(UNIQUE_NAMES))
        fillable = {source.id for source in fillable_sources(GAME_DATA, True)}
        for source in sources:
            self.assertIn(source.id, fillable)
            self.assertTrue(source.has_price, source.name)
            self.assertFalse(source.forbid_precious, source.name)
            self.assertIsNotNone(source.event_code, source.name)

    def test_unique_shelves_can_hold_progression(self) -> None:
        progression = {"Tree Gem"}
        for source in shopsanity_sources(GAME_DATA):
            self.assertFalse(forbid_progression(
                forbid_precious=source.forbid_precious,
                name="Tree Gem",
                progression=progression,
            ), source.name)

    def test_placement_includes_unique_ids_and_records_the_flag(self) -> None:
        document = build_placement_document(
            LogicSettings(shopsanity=True, starting_gold=9999),
            _placements(True),
            [*REQUIRED_STARTING_ITEMS, "Iron Flail"],
            player="YourName",
        )
        self.assertTrue(document["gameSettings"]["shopsanity"])
        self.assertEqual(document["gameSettings"]["startingGold"], 9999)
        self.assertIn("Iron Flail", document["randomizerSettings"]["startingInventory"])
        for location_id in UNIQUE_IDS:
            self.assertIn(str(location_id), document["placements"])

    def test_next_hints_every_unique_on_the_counter(self) -> None:
        clear = _purchase_flags(set())
        self.assertEqual(
            shop_hint_locations(MAP_NAOMI_SHOP, SHOP_HINT_NEXT, clear, 0, shopsanity=True),
            [365, 366, 367, 273],
        )
        self.assertEqual(
            shop_hint_locations(MAP_LURVY_SHOP, SHOP_HINT_NEXT, clear, 0, shopsanity=True),
            [368, 369, 370, 371, 266],
        )
        self.assertEqual(
            shop_hint_locations(MAP_NAOMI_SHOP, SHOP_HINT_ALL, clear, 0, shopsanity=True),
            [365, 366, 367, 273],
        )
        self.assertEqual(
            shop_hint_locations(MAP_LURVY_SHOP, SHOP_HINT_ALL, clear, 0, shopsanity=True),
            [368, 369, 370, 371, 266, 267],
        )


if __name__ == "__main__":
    unittest.main()
