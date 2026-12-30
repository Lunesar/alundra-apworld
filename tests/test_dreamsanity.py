# Dreamsanity on vs off. Runs without an Archipelago install.

from __future__ import annotations

import ast
import importlib.machinery
import itertools
import random
import json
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

from alundra.checks import LOCATION_CHECKS
from alundra.data import (
    GAME_DATA,
    FILLER_ITEMS,
    GILDER_ITEMS,
    ITEM_COUNT,
    REQUIRED_STARTING_ITEMS,
    fillable_sources,
    priced_shelf_allows_item,
    shopsanity_sources,
)
from alundra.hints import roll_hints
from alundra.logic import (
    LogicSettings,
    build_graph,
    build_item_pool,
    explore,
    full_inventory,
    search_world,
    settings_from_slot_data,
)
from alundra.placement import PlacementError, build_placement_document


DREAM_NODES = (
    "wendells_dream",
    "olens_nightmare",
    "bonaires_dream",
    "klines_nightmare",
    "giless_dream",
    "meias_dream",
    "elenes_dream",
    "nestuss_dream",
)
DREAM_CHEST_IDS = tuple(range(314, 353))
DREAM_KEY_IDS = tuple(range(353, 365))
UNIQUE_SHELF_IDS = tuple(range(365, 372))

# Items that open each dream on the placeholder edges from Inoa and overworld_c2.
# Kline's Nightmare is not listed: any one of four ranged weapons opens it.
KLINE_WEAPONS = ("Bomb", "Hunter's Bow", "Fire Wand", "Ice Wand")
DREAM_GATES = {
    "wendells_dream": (),
    "olens_nightmare": (),
    "bonaires_dream": ("Bomb",),
    "giless_dream": ("Iron Flail", "Hunter's Bow", "Bomb"),
    "meias_dream": ("Merman Boots",),
    "elenes_dream": ("Iron Flail", "Merman Boots", "Sand Cape"),
    "nestuss_dream": ("Fire Wand",),
}


def _load(name: str):
    return json.loads((_world / "data" / name).read_text(encoding="utf-8"))


def _dream_chests():
    return [source for source in GAME_DATA.sources if source.dreamsanity]


def _dream_keys():
    return [source for source in GAME_DATA.vanilla_checks if source.dreamsanity]


def _placements(shopsanity: bool, dreamsanity: bool) -> dict[int, int]:
    return {
        source.id: (index % (ITEM_COUNT - 1)) + 1
        for index, source in enumerate(GAME_DATA.sources)
        if (shopsanity or not source.shopsanity) and (dreamsanity or not source.dreamsanity)
    }


def _document(settings: LogicSettings, placements: dict[int, int]) -> dict:
    return build_placement_document(
        settings, placements, list(REQUIRED_STARTING_ITEMS), player="YourName",
    )


def _option_default(class_name: str) -> object:
    # options.py imports Archipelago, so read the class default from its syntax tree.
    tree = ast.parse((_world / "options.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for statement in node.body:
                if (
                    isinstance(statement, ast.Assign)
                    and len(statement.targets) == 1
                    and isinstance(statement.targets[0], ast.Name)
                    and statement.targets[0].id == "default"
                ):
                    return ast.literal_eval(statement.value)
    raise AssertionError(f"{class_name} has no default in options.py")


class DreamsanityDataTests(unittest.TestCase):
    def test_dream_chests_are_39_sources_in_the_eight_dream_nodes(self) -> None:
        chests = _dream_chests()
        self.assertEqual([source.id for source in chests], list(DREAM_CHEST_IDS))
        self.assertEqual(len(chests), 39)
        self.assertEqual({source.node_id for source in chests}, set(DREAM_NODES))
        for source in chests:
            self.assertFalse(source.shopsanity, source.pretty_name)
            self.assertFalse(source.forbid_precious, source.pretty_name)
            self.assertFalse(source.has_price, source.pretty_name)
            self.assertIsNotNone(source.event_code, source.pretty_name)
            self.assertIsNotNone(source.vanilla_item, source.pretty_name)

    def test_dream_keys_are_12_locked_watched_checks(self) -> None:
        keys = _dream_keys()
        self.assertEqual([source.id for source in keys], list(DREAM_KEY_IDS))
        self.assertEqual(len(keys), 12)
        watched = {check.location_id: check for check in LOCATION_CHECKS}
        fillable_ids = {source.id for source in GAME_DATA.sources}
        for source in keys:
            self.assertEqual(source.vanilla_item, "Key", source.pretty_name)
            self.assertIn(source.node_id, DREAM_NODES, source.pretty_name)
            self.assertIsNotNone(source.event_code, source.pretty_name)
            self.assertIn(source.id, watched, source.pretty_name)
            self.assertEqual(watched[source.id].event_code, source.event_code)
            self.assertNotIn(source.id, fillable_ids, source.pretty_name)
        for shopsanity, dreamsanity in itertools.product((False, True), repeat=2):
            fillable = {source.id for source in fillable_sources(GAME_DATA, shopsanity, dreamsanity)}
            self.assertTrue(set(DREAM_KEY_IDS).isdisjoint(fillable), (shopsanity, dreamsanity))

    def test_dream_regions_can_be_hinted_as_required(self) -> None:
        regions = {region.name: region for region in GAME_DATA.regions}
        for node_id in DREAM_NODES:
            owners = [region for region in GAME_DATA.regions if node_id in region.node_ids]
            self.assertEqual(len(owners), 1, node_id)
            self.assertTrue(owners[0].can_be_hinted_as_required, owners[0].name)
            self.assertEqual(owners[0].hint_phrase, f"in {owners[0].name}")
        self.assertEqual(len([name for name in regions if "Dream" in name or "Nightmare" in name]), 8)


class DreamsanityOptionTests(unittest.TestCase):
    def test_defaults_off(self) -> None:
        self.assertFalse(LogicSettings().dreamsanity)
        self.assertEqual(_option_default("Dreamsanity"), 0)

    def test_slot_data_sets_dreamsanity_and_a_missing_key_keeps_it(self) -> None:
        self.assertTrue(settings_from_slot_data(LogicSettings(), {"dreamsanity": True}).dreamsanity)
        self.assertFalse(
            settings_from_slot_data(LogicSettings(dreamsanity=True), {"dreamsanity": False}).dreamsanity,
        )
        self.assertTrue(settings_from_slot_data(LogicSettings(dreamsanity=True), {"dreamsanity": 1}).dreamsanity)
        self.assertTrue(settings_from_slot_data(LogicSettings(dreamsanity=True), {}).dreamsanity)
        self.assertFalse(settings_from_slot_data(LogicSettings(), {"shopsanity": True}).dreamsanity)


class DreamsanityFillTests(unittest.TestCase):
    def test_fillable_sources_follow_each_option_on_its_own(self) -> None:
        everything = {source.id for source in GAME_DATA.sources}
        for shopsanity, dreamsanity in itertools.product((False, True), repeat=2):
            fillable = {source.id for source in fillable_sources(GAME_DATA, shopsanity, dreamsanity)}
            with self.subTest(shopsanity=shopsanity, dreamsanity=dreamsanity):
                self.assertEqual(set(DREAM_CHEST_IDS) <= fillable, dreamsanity)
                self.assertEqual(set(UNIQUE_SHELF_IDS) <= fillable, shopsanity)
                expected = len(everything) - (0 if shopsanity else 7) - (0 if dreamsanity else 39)
                self.assertEqual(len(fillable), expected)
                # Toggling Dreamsanity changes nothing outside the dream chests.
                self.assertEqual(
                    fillable - set(DREAM_CHEST_IDS),
                    {source.id for source in fillable_sources(GAME_DATA, shopsanity, False)}
                    - set(DREAM_CHEST_IDS),
                )
        self.assertEqual([source.id for source in shopsanity_sources(GAME_DATA)], list(UNIQUE_SHELF_IDS))

    def test_placement_records_dreamsanity_and_the_dream_chests(self) -> None:
        for shopsanity, dreamsanity in itertools.product((False, True), repeat=2):
            with self.subTest(shopsanity=shopsanity, dreamsanity=dreamsanity):
                document = _document(
                    LogicSettings(shopsanity=shopsanity, dreamsanity=dreamsanity),
                    _placements(shopsanity, dreamsanity),
                )
                self.assertIs(document["gameSettings"]["dreamsanity"], dreamsanity)
                self.assertIs(document["gameSettings"]["shopsanity"], shopsanity)
                placed = {int(location_id) for location_id in document["placements"]}
                self.assertEqual(set(DREAM_CHEST_IDS) <= placed, dreamsanity)
                self.assertEqual(set(UNIQUE_SHELF_IDS) <= placed, shopsanity)
                self.assertTrue(set(DREAM_KEY_IDS).isdisjoint(placed))

    def test_placement_rejects_dream_chests_that_do_not_match_the_option(self) -> None:
        with self.assertRaises(PlacementError):
            _document(LogicSettings(dreamsanity=False), _placements(False, True))
        with self.assertRaises(PlacementError):
            _document(LogicSettings(dreamsanity=True), _placements(False, False))

    def test_pool_grows_by_39_filler_with_shopsanity_on_or_off(self) -> None:
        for shopsanity in (False, True):
            base = LogicSettings(shopsanity=shopsanity, restocking_shop_items="randomized")
            off = build_item_pool(GAME_DATA, base)
            on = build_item_pool(GAME_DATA, replace(base, dreamsanity=True))
            with self.subTest(shopsanity=shopsanity):
                self.assertEqual(len(on), len(off) + 39)
                added = Counter(on) - Counter(off)
                self.assertEqual(sum(added.values()), 39)
                self.assertTrue(set(added) <= set(FILLER_ITEMS), added)

    def test_both_options_on_add_48_locations(self) -> None:
        neither = len(fillable_sources(GAME_DATA, False, False))
        both = len(fillable_sources(GAME_DATA, True, True))
        self.assertEqual(both, neither + 7 + 39)

    def test_dream_chests_are_not_priced_shelves(self) -> None:
        # A chest has no price, so the no-gilder rule for priced shelves does not apply.
        for source in _dream_chests():
            for name in GILDER_ITEMS:
                self.assertTrue(
                    priced_shelf_allows_item(source, GAME_DATA.item_by_name[name]),
                    (source.pretty_name, name),
                )


class DreamsanityLogicTests(unittest.TestCase):
    def test_each_dream_opens_with_its_gate_items(self) -> None:
        # Named tiers, so the gate items are the ones world_path.json lists.
        graph = build_graph(GAME_DATA, LogicSettings(dreamsanity=True, progressive_items=False))
        base = Counter(REQUIRED_STARTING_ITEMS)
        for node_id, gate in DREAM_GATES.items():
            with self.subTest(dream=node_id):
                owned = base + Counter(gate)
                self.assertIn(node_id, explore(graph, owned))
                for missing in gate:
                    without = owned.copy()
                    without[missing] -= 1
                    self.assertNotIn(node_id, explore(graph, without), missing)

    def test_klines_nightmare_opens_with_any_one_ranged_weapon(self) -> None:
        # Playtesting: the boss needs a ranged weapon. Bombs are the vanilla
        # choice, and the bow, the Fire Wand, and the Ice Wand also work.
        paths = [
            path for path in _load("world_path.json")
            if {path["fromId"], path["toId"]} == {"inoa", "klines_nightmare"}
        ]
        into = [path for path in paths if path["fromId"] == "inoa"]
        back = [path for path in paths if path["fromId"] == "klines_nightmare"]
        self.assertEqual(sorted(tuple(path.get("requiredItems", ())) for path in into),
                         sorted((weapon,) for weapon in KLINE_WEAPONS))
        self.assertTrue(all(not path.get("twoWay", False) for path in into))
        self.assertEqual(len(back), 1)
        self.assertEqual(back[0].get("requiredItems", []), [])

        base = Counter(REQUIRED_STARTING_ITEMS)
        for progressive in (False, True):
            graph = build_graph(GAME_DATA, LogicSettings(dreamsanity=True, progressive_items=progressive))
            with self.subTest(progressive_items=progressive):
                self.assertNotIn("klines_nightmare", explore(graph, base))
                for weapon in KLINE_WEAPONS:
                    if progressive and weapon == "Hunter's Bow":
                        continue
                    self.assertIn("klines_nightmare", explore(graph, base + Counter([weapon])), weapon)
                # Progressive mode turns the Hunter's Bow into one Bow upgrade.
                # The wands and Bombs are not progressive.
                if progressive:
                    self.assertIn("klines_nightmare", explore(graph, base + Counter(["Bow upgrade"])))
                # Leaving needs nothing, even with none of the four.
                reached = explore(graph, base + Counter(["Bomb"]))
                self.assertIn("klines_nightmare", reached)
                self.assertIn("inoa", reached)

    def test_every_dream_is_reachable_with_everything_and_returns(self) -> None:
        graph = build_graph(GAME_DATA, LogicSettings(dreamsanity=True))
        reached = explore(graph, full_inventory(graph))
        for node_id in DREAM_NODES:
            self.assertIn(node_id, reached)
        # Two-way edges: each dream leads back out to where it was entered.
        for node_id in DREAM_NODES:
            back = [
                edge for edge in graph.edges
                if edge.origin == node_id and edge.destination in ("inoa", "overworld_c2")
            ]
            self.assertEqual(len(back), 1, node_id)

    def test_dream_paths_do_not_depend_on_the_option(self) -> None:
        # The option only adds or removes chests. The graph is the same either way.
        self.assertEqual(
            build_graph(GAME_DATA, LogicSettings(dreamsanity=True)).edges,
            build_graph(GAME_DATA, LogicSettings(dreamsanity=False)).edges,
        )


class ShippedDataIntegrityTests(unittest.TestCase):
    def test_ids_1_to_373_are_complete_and_unique(self) -> None:
        sources = _load("item_source.json")
        unused = [entry for entry in _load("item_sources_unused.json") if "id" in entry]
        ids = [entry["id"] for entry in (*sources, *unused)]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sorted(ids), list(range(1, 372)))

    def test_names_and_addresses_are_unique(self) -> None:
        entries = [*_load("item_source.json"), *_load("item_sources_unused.json")]
        raw = Counter(entry["name"] for entry in entries)
        self.assertEqual([name for name, count in raw.items() if count > 1], [])
        pretty = Counter(source.pretty_name for source in GAME_DATA.source_by_id.values())
        self.assertEqual([name for name, count in pretty.items() if count > 1], [])
        addresses: Counter[str] = Counter()
        for entry in entries:
            address = entry.get("address")
            if isinstance(address, str) and address:
                addresses[address.upper()] += 1
        self.assertEqual([address for address, count in addresses.items() if count > 1], [])

    def test_every_node_resolves_and_belongs_to_one_region(self) -> None:
        nodes = set(_load("world_node.json"))
        # Unused rows without an id are notes the loader skips.
        unused = [entry for entry in _load("item_sources_unused.json") if "id" in entry]
        for entry in [*_load("item_source.json"), *unused]:
            self.assertIn(entry["nodeId"], nodes, entry["name"])
        for path in _load("world_path.json"):
            self.assertIn(path["fromId"], nodes, path)
            self.assertIn(path["toId"], nodes, path)
        owners = Counter(node_id for region in _load("world_region.json") for node_id in region["nodeIds"])
        self.assertEqual([node_id for node_id, count in owners.items() if count > 1], [])
        self.assertEqual(set(owners) - nodes, set())
        self.assertEqual(nodes - set(owners), set())

    def test_option_groups_are_the_expected_id_ranges(self) -> None:
        sources = _load("item_source.json")
        unused = _load("item_sources_unused.json")
        dream_chests = sorted(entry["id"] for entry in sources if entry.get("dreamsanity"))
        shelves = sorted(entry["id"] for entry in sources if entry.get("shopsanity"))
        dream_keys = sorted(entry["id"] for entry in unused if entry.get("dreamsanity"))
        self.assertEqual(dream_chests, list(DREAM_CHEST_IDS))
        self.assertEqual(shelves, list(UNIQUE_SHELF_IDS))
        self.assertEqual(dream_keys, list(DREAM_KEY_IDS))
        self.assertEqual([entry["id"] for entry in sources if entry.get("dreamsanity") and entry.get("shopsanity")], [])




def _place_progression(settings: LogicSettings, seed: int) -> tuple[object, dict[int, str]]:
    """Park the progression copies on checks the walk can already reach, so the seed is beatable."""
    graph = build_graph(GAME_DATA, settings)
    needed = full_inventory(graph)
    remaining = Counter({name: count for name, count in needed.items() if count})
    placements: dict[int, str] = {}
    unused = [
        source for source in fillable_sources(GAME_DATA, settings.shopsanity, settings.dreamsanity)
        if not source.forbid_precious
    ]
    random.Random(seed).shuffle(unused)
    while sum(remaining.values()):
        found = search_world(graph, GAME_DATA, placements, REQUIRED_STARTING_ITEMS)
        open_ids = [source.id for source in unused if source.node_id in found.nodes]
        if not open_ids:
            raise AssertionError("no open check for the remaining progression")
        choice = next(name for name, count in remaining.items() if count)
        placements[open_ids[0]] = choice
        remaining[choice] -= 1
        unused = [source for source in unused if source.id != open_ids[0]]
    return graph, placements


class DreamsanityHintTests(unittest.TestCase):
    def _area_hints(self, dreamsanity: bool) -> tuple[list[str], list[int]]:
        settings = LogicSettings(dreamsanity=dreamsanity)
        texts: list[str] = []
        registered: list[int] = []
        for seed in range(40):
            graph, placements = _place_progression(settings, seed)
            hints = roll_hints(
                graph, GAME_DATA, random.Random(seed), placements,
                starting_inventory=REQUIRED_STARTING_ITEMS,
                dreamsanity=dreamsanity,
            )
            for hint in hints:
                if hint.text.startswith(("nothing of interest", "something useful")):
                    texts.append(hint.text)
                    registered.append(hint.check.location)
        return texts, registered

    def test_dream_areas_are_hinted_when_dreamsanity_is_on(self) -> None:
        texts, registered = self._area_hints(True)
        self.assertTrue([text for text in texts if "Dream" in text or "Nightmare" in text])
        self.assertTrue(set(DREAM_CHEST_IDS).intersection(registered))
        self.assertTrue(set(DREAM_KEY_IDS).isdisjoint(registered))

    def test_dream_areas_are_not_hinted_when_dreamsanity_is_off(self) -> None:
        texts, registered = self._area_hints(False)
        self.assertFalse([text for text in texts if "Dream" in text or "Nightmare" in text])
        self.assertTrue(set(DREAM_CHEST_IDS).isdisjoint(registered))
        self.assertTrue(set(DREAM_KEY_IDS).isdisjoint(registered))


if __name__ == "__main__":
    unittest.main()
